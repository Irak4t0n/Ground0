#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 Irak4t0n
# SPDX-License-Identifier: MIT
"""Ground0 helper: the slow, occasional work the launcher hands off.

  ground0-helper.py index            write ~/.cache/ground0/index.tsv
  ground0-helper.py apply UUID...    update those store apps through 0Hero
  ground0-helper.py heal             finish an install that was cut short and
                                     clear the Store's record of it

index.tsv has one line per launcher entry:
    exec <TAB> category <TAB> uuid <TAB> installed version <TAB> new version <TAB> title
"new version" is empty when the app is current or is not a store app.

Categories come from the CardputerZero store registry. Apps the store does
not know fall back to their .desktop Categories, then to "Other".
Updates are applied by 0Hero's engine (zerohero_core), so the Store's own
transaction flow is used; without 0Hero installed, "apply" reports that.

"apply" and "heal" hand themselves to a systemd unit of their own. An update
runs underneath the launcher, and some packages restart the launcher from
their install script; systemd would then kill the install together with the
launcher and leave the package half set up and the Store locked. In its own
unit the work carries on whatever happens to the launcher.
"""
import fcntl
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
CACHE = os.environ.get("GROUND0_CACHE_DIR") or os.path.join(HOME, ".cache", "ground0")
INDEX = os.path.join(CACHE, "index.tsv")
REGISTRY_CACHE = os.path.join(CACHE, "registry.json")
LOG = os.path.join(CACHE, "update.log")
LOCK = os.path.join(CACHE, "update.lock")
CATALOG_LOCK = os.path.join(CACHE, "catalog.lock")   # held while the Store refreshes its catalog
HEAL_LOG = os.path.join(CACHE, "heal.log")
HEAL_STAMP = os.path.join(CACHE, "heal.stamp")
HEAL_EVERY = 120      # seconds; a healed package may restart the launcher, which asks again
HEAL_TRIES = 3        # a package that still will not finish after this many starts is left alone
STORE_STATE = os.environ.get("GROUND0_STORE_STATE") or os.path.join(HOME, ".local", "share", "cardputerzero-appstore")
APPS_DIR = os.environ.get("GROUND0_APPS_DIR", "/usr/share/APPLaunch/applications")
REGISTRY_URL = "https://cardputerzero.github.io/generated/registry.json"
REGISTRY_MAX_AGE = 6 * 3600
STORE_BIN = os.environ.get("GROUND0_STORE_BIN") or "/usr/share/APPLaunch/bin/M5CardputerZero-AppStore"
STORE_CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache"), "cardputerzero-appstore")
ZEROHERO_DIR = "/usr/share/APPLaunch/apps/zerohero"

DESKTOP_CATEGORY = [  # first match wins
    ("Game", "Games"), ("Emulator", "Emulators"), ("AudioVideo", "Media"), ("Audio", "Media"),
    ("Video", "Media"), ("Network", "Radio & Comms"), ("Development", "Development"),
    ("Education", "Education"), ("Security", "Security"), ("Settings", "System Tools"),
    ("System", "System Tools"), ("Utility", "System Tools"),
]


def vtuple(v):
    """A version as numbers, for comparing: "1.0" equals "1.0.0", "0.6.24-rev2" is newer than "-rev1"."""
    parts = []
    for piece in re.split(r"[.\-+~_:]", str(v)):
        digits = re.search(r"\d+", piece)
        parts.append(int(digits.group()) if digits else 0)
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def dpkg_versions(packages):
    """{package: version} for the packages dpkg has fully installed."""
    packages = sorted({p for p in packages if p})
    if not packages:
        return {}
    try:
        r = subprocess.run(["dpkg-query", "-W", "-f=${Package}\\t${Version}\\t${db:Status-Abbrev}\\n"] + packages,
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return {}
    found = {}
    for line in r.stdout.splitlines():
        name, _, rest = line.partition("\t")
        version, _, state = rest.partition("\t")
        if name and version and state.startswith("ii"):
            found[name] = version
    return found


def dpkg_owners(paths):
    """{path: package} for the files dpkg installed, one package each."""
    paths = sorted({p for p in paths if p})
    if not paths:
        return {}
    try:
        r = subprocess.run(["dpkg-query", "-S"] + paths, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return {}
    found = {}
    for line in r.stdout.splitlines():
        owner, _, path = line.partition(": ")
        if path in paths and re.fullmatch(r"[a-z0-9][a-z0-9+.\-]*(:[a-z0-9\-]+)?", owner):
            found[path] = owner.split(":")[0]
    return found


def newer(new, have):
    """True when version `new` is later than `have`, by dpkg's own rules ("0.0.2~dev0"
    and "0.0.2.dev0" are not the same thing to dpkg, and it is dpkg that installs)."""
    new, have = str(new).strip(), str(have).strip()
    if not new or not have or new == have:
        return False
    if vtuple(new) == vtuple(have):     # one version in two spellings ("2.0" and "2.0.0",
        return False                    # "0.0.2~dev0" and "0.0.2.dev0"): never an update
    try:
        r = subprocess.run(["dpkg", "--compare-versions", new, "gt", have], capture_output=True, timeout=20)
        if r.returncode in (0, 1) and not r.stderr.strip():
            return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        pass
    return vtuple(new) > vtuple(have)


def record_package(meta):
    """The package name in one of the Store's installed-app records."""
    package = meta.get("package")
    if isinstance(package, str) and package:
        return package
    base = re.sub(r"^[0-9a-f]{12,}-", "", os.path.basename(str(meta.get("deb_path") or "")))
    match = re.match(r"(.+)_([^_]+)_[^_]+\.deb$", base)
    return match.group(1) if match else ""


def catalog_apps(data):
    """The app records in a catalog file. It is somebody else's file and comes in
    more than one shape: the public registry ({"apps": [...]}), the Store's own
    copy ({"full": {"apps": [...]}, ...}), or a bare list. Anything else is
    treated as "no catalog", never as an error."""
    parts = [data.get("full"), data.get("index"), data] if isinstance(data, dict) else [data]
    for part in parts:
        apps = part.get("apps") if isinstance(part, dict) else part
        if isinstance(apps, list):
            apps = [a for a in apps if isinstance(a, dict)]
            if apps:
                return apps
    return []


def registry(allow_fetch=True):
    """Ground0's own copy of the public catalog: fresh cache, else a download,
    else a stale cache, else nothing."""
    try:
        fresh = time.time() - os.path.getmtime(REGISTRY_CACHE) < REGISTRY_MAX_AGE
    except OSError:
        fresh = False
    if not fresh and allow_fetch:
        tmp = REGISTRY_CACHE + ".part"
        try:
            subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "40", "-o", tmp, REGISTRY_URL],
                           check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            json.load(open(tmp))          # refuse a truncated download
            os.replace(tmp, REGISTRY_CACHE)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
    try:
        return catalog_apps(json.load(open(REGISTRY_CACHE)))
    except Exception:
        return []


def store_catalog():
    """The catalog the Store itself is using, or None when it has none yet.

    The Store installs what its own catalog lists, and that catalog can differ
    from the public one: it keeps a copy per server (Auto, Default, CN) and
    refreshes it only when asked. The copy it refreshed last is the one it looks
    apps up in."""
    files = glob.glob(os.path.join(STORE_CACHE, "registry-*.json"))
    try:
        files.sort(key=os.path.getmtime, reverse=True)
    except OSError:
        return None
    for path in files:
        try:
            apps = catalog_apps(json.load(open(path)))
        except Exception:
            continue
        if apps:
            return apps
    return None


def sync_store():
    """Have the Store refresh its catalog, unless that was seen to in the last ten
    minutes. Never while the Store, 0Hero or an update is at work."""
    try:
        if time.time() - os.path.getmtime(CATALOG_LOCK) < 600:
            return
    except OSError:
        pass
    if store_work_running():
        return
    with open(CATALOG_LOCK, "w") as lock:       # writing it also notes when this was last seen to
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            subprocess.run([STORE_BIN, "--sync"], timeout=300, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass


class Catalog:
    """Look an installed app up in a catalog: by the Store's id, else by package name."""

    def __init__(self, apps):
        self.by_uuid, self.by_package = {}, {}
        for a in apps or []:
            if isinstance(a.get("uuid"), str) and a["uuid"]:
                self.by_uuid[a["uuid"]] = a
            download = a.get("download")
            package = download.get("package") if isinstance(download, dict) else None
            if isinstance(package, str) and package:    # apps without a package name must not match each other
                self.by_package[package] = a

    def find(self, uuid, package):
        return self.by_uuid.get(uuid) or (self.by_package.get(package) if package else None)

    def update_for(self, uuid, package, have):
        """The version this catalog would bring the app to, or "" when it is current."""
        entry = self.find(uuid, package)
        latest = str(entry.get("version") or "") if entry else ""
        return latest if have and newer(latest, have) else ""


def desktop_fields(path):
    """Name, Exec and Categories of a launcher entry, read the way the launcher reads
    it: only the [Desktop Entry] group, blanks around the "=" ignored, and the last
    of a repeated key wins. The index is matched to the launcher's apps by Exec, so
    the two have to agree on what that line says."""
    fields = {}
    inside = False
    try:
        for line in open(path, errors="replace"):
            line = line.rstrip("\n").rstrip("\r")
            if not line or line[0] in "#;":
                continue
            if line[0] == "[":
                inside = line == "[Desktop Entry]"
                continue
            key, sep, value = line.partition("=")
            key = key.strip(" \t")
            if inside and sep and key in ("Name", "Exec", "Categories"):
                fields[key] = value.strip(" \t")
    except OSError:
        pass
    return fields


def installed_view():
    """{launcher entry: (store id, package, installed version)} for the apps the Store installed.

    The Store's record says which app an entry belongs to. What is installed is
    what dpkg says: the Store's record of the version can lag behind (an update
    that installed but was never written back), and such an app then showed as
    needing its update for good, however often it was updated. When dpkg does not
    know the package by the name in the record, the package that owns the entry
    is the app's package."""
    try:
        installed = json.load(open(os.path.join(STORE_STATE, "installed.json")))
    except Exception:
        installed = {}
    if not isinstance(installed, dict):
        installed = {}
    view = {}
    for uuid, meta in installed.items():
        if not isinstance(meta, dict):
            continue
        files = meta.get("files")
        for path in files if isinstance(files, list) else []:
            if isinstance(path, str) and path.endswith(".desktop"):
                view[os.path.realpath(path)] = (str(uuid), record_package(meta), str(meta.get("version") or ""))
    real = dpkg_versions(package for _, package, _ in view.values())
    owners = dpkg_owners(path for path, (_, package, _) in view.items() if package not in real)
    real.update(dpkg_versions(owners.values()))
    for path, (uuid, package, recorded) in view.items():
        if package not in real and path in owners:
            package = owners[path]
        view[path] = (uuid, package, real.get(package) or recorded)
    return view


def build_index():
    os.makedirs(CACHE, exist_ok=True)
    public = Catalog(registry())
    view = installed_view()
    # Ground0's own copy of the public catalog is how it hears of updates without
    # waking the Store. What the Store will install is in the Store's own catalog,
    # so that one decides. When the two disagree about an installed app and the
    # Store's is the older copy, the Store is asked to refresh first.
    theirs = store_catalog()
    store = Catalog(theirs) if theirs is not None else public
    if theirs is not None and any(public.update_for(*app) and not store.update_for(*app) for app in view.values()):
        try:
            behind = max(os.path.getmtime(f) for f in glob.glob(os.path.join(STORE_CACHE, "registry-*.json"))) \
                < os.path.getmtime(REGISTRY_CACHE)
        except (OSError, ValueError):
            behind = False
        if behind:
            sync_store()
            store = Catalog(store_catalog() or [])

    lines = []
    for desk in sorted(glob.glob(os.path.join(APPS_DIR, "*.desktop"))):
        f = desktop_fields(desk)
        if not f.get("Exec"):
            continue
        uuid, package, have = view.get(os.path.realpath(desk), ("", "", ""))
        new = store.update_for(uuid, package, have)
        entry = public.find(uuid, package) or store.find(uuid, package)
        category = ""
        if entry:
            categories = entry.get("categories")
            if isinstance(categories, str):
                category = categories
            elif isinstance(categories, list) and categories and isinstance(categories[0], str):
                category = categories[0]
            if isinstance(entry.get("uuid"), str) and entry["uuid"]:
                uuid = entry["uuid"]
        if not category:
            wanted = f.get("Categories", "")
            category = next((ours for theirs, ours in DESKTOP_CATEGORY if theirs in wanted), "Other")
        clean = lambda s: str(s).replace("\t", " ").replace("\n", " ")
        lines.append("\t".join(clean(x) for x in (f["Exec"], category, uuid, have, new, f.get("Name", ""))))

    text = "\n".join(lines) + "\n"
    try:
        if open(INDEX).read() == text:      # unchanged: leave the file (and its date) alone,
            return len(lines)               # so the launcher does not reload for nothing
    except OSError:
        pass
    tmp = INDEX + ".part"
    with open(tmp, "w") as out:
        out.write(text)
    os.replace(tmp, INDEX)
    return len(lines)


def log(message):
    with open(LOG, "a") as out:
        out.write(message.rstrip("\n") + "\n")


def hand_over(arguments):
    """Start this helper again in a systemd unit of its own. True when that worked."""
    if os.environ.get("GROUND0_DETACHED") == "1":
        return False
    runner = shutil.which("systemd-run")
    if not runner or not os.environ.get("XDG_RUNTIME_DIR"):
        return False
    command = [runner, "--user", "--quiet", "--collect", "--setenv=GROUND0_DETACHED=1"]
    for name in ("GROUND0_CACHE_DIR", "GROUND0_STORE_STATE", "GROUND0_APPS_DIR"):
        if os.environ.get(name):
            command.append("--setenv=%s=%s" % (name, os.environ[name]))
    command += [sys.executable or "python3", os.path.abspath(__file__)] + list(arguments)
    try:
        return subprocess.run(command, timeout=20, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def package_work_running():
    """True while dpkg or apt is busy: somebody else's install is not ours to finish."""
    for name in ("dpkg", "apt", "apt-get"):
        try:
            if subprocess.run(["pgrep", "-x", name], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=10).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    return False


def store_work_running():
    """True while the Store, 0Hero or another update of ours is at work."""
    for pattern in ("M5CardputerZero-AppStore", "zerohero", "ground0-helper.py apply"):
        try:
            found = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True, timeout=10).stdout.split()
        except (OSError, subprocess.SubprocessError):
            continue
        if [pid for pid in found if pid.isdigit() and int(pid) != os.getpid()]:
            return True
    return False


def cut_short(listing=None):
    """Packages dpkg left unpacked or half configured (an install that was interrupted)."""
    if listing is None:
        try:
            listing = subprocess.run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}\t${Package}\n"],
                                     capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    names = []
    for line in listing.splitlines():
        state, _, name = line.partition("\t")
        if len(state) >= 2 and state[1] in ("U", "F") and name.strip():
            names.append(name.strip())
    return names


def finish_packages(note=lambda message: None):
    """Finish what an interrupted install left behind. True when nothing is left half done."""
    names = cut_short()
    if not names:
        return True
    note("finishing %s" % ", ".join(names))
    environment = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    try:
        subprocess.run(["sudo", "-n", "dpkg", "--configure"] + names, env=environment, timeout=900,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
    left = cut_short()
    if left:
        note("still unfinished: %s" % ", ".join(left))
    return not left


def heal():
    """Run at launcher start: put right an install that was cut short, without being asked."""
    os.makedirs(CACHE, exist_ok=True)
    try:
        if time.time() - os.path.getmtime(HEAL_STAMP) < HEAL_EVERY:
            return 0
    except OSError:
        pass
    if package_work_running() or store_work_running():
        return 0

    def note(message):
        with open(HEAL_LOG, "a") as out:
            out.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))

    # A record that is only seconds old belongs to an install that is still starting.
    try:
        pending = time.time() - os.path.getmtime(os.path.join(STORE_STATE, "pending-package.json")) > 60
    except OSError:
        pending = False
    broken = cut_short()
    if not broken and not pending:
        return 0
    # A package whose own install script fails can never be finished from here.
    # The stamp remembers which packages were tried and how often; once the same
    # ones have failed HEAL_TRIES times they are left for their owner to sort out.
    names = " ".join(sorted(broken))
    try:
        before, _, count = open(HEAL_STAMP).read().strip().rpartition("\t")
        tries = int(count) if before == names else 0
    except (OSError, ValueError):
        tries = 0
    if broken and tries >= HEAL_TRIES:
        if not pending:
            return 0
    else:
        with open(HEAL_STAMP, "w") as out:
            out.write("%s\t%d\n" % (names, tries + 1 if broken else 0))
        if finish_packages(note):
            open(HEAL_STAMP, "w").close()
        elif tries + 1 >= HEAL_TRIES:
            note("giving up on these until something changes")
    if pending and os.path.isfile(os.path.join(ZEROHERO_DIR, "zerohero_core.py")):
        sys.path.insert(0, ZEROHERO_DIR)
        try:
            import zerohero_core as hero
            if hero.store_busy():
                note("Store record cleared" if hero.repair_pending() else "Store record could not be cleared")
        except Exception as error:
            note("Store record not checked: %s" % str(error)[:120])
    try:
        build_index()
    except Exception:
        pass
    return 0


def wanted_updates(hero, uuids):
    """The updates asked for, decided the way the Updates list decides: the same
    records, the same answers from dpkg, the Store's own catalog. The list and
    the updater then cannot go on disagreeing about an app.

    0Hero's engine installs them, but its own list is not used to choose: 0Hero
    1.0.0 reads "0.1.0-rev10" and "0.1.0-rev11" as the same version, and it
    passes over an app whose record does not name its package.
    """
    # Not while the index has the Store refreshing. Writing the file also notes
    # that the Store's catalog is being looked after right now (0Hero has it
    # refreshed first when it is more than ten minutes old).
    with open(CATALOG_LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        store = Catalog(hero.registry_apps())
    # The ids asked for come from this helper's copy of the public catalog. The
    # Store may be reading a server whose ids are not the same, so an app is also
    # recognised by its package name.
    public = Catalog(registry(allow_fetch=False))
    packages = {package for package, a in public.by_package.items() if a.get("uuid") in uuids}
    found = {}
    for uuid, package, have in installed_view().values():
        app = store.find(uuid, package)
        if not app or not app.get("uuid"):
            continue
        if app["uuid"] not in uuids and uuid not in uuids and package not in packages:
            continue
        new = store.update_for(uuid, package, have)
        if new:
            found[app["uuid"]] = hero.Update(app["uuid"], app.get("title") or package, package, have, new)
    own = getattr(hero, "SELF_PACKAGE", "")
    return sorted(found.values(), key=lambda u: (u.package == own, u.title.lower()))   # 0Hero itself last


def update_lock():
    """The lock an update holds while it runs, or None when another update has it."""
    os.makedirs(CACHE, exist_ok=True)
    handle = open(LOCK, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def apply_updates(uuids):
    os.makedirs(CACHE, exist_ok=True)
    # One update at a time. A second one (asked for after Esc, or by a launcher that
    # restarted while the first was still running) leaves the log alone: the screen
    # then simply follows the update that is already under way.
    lock = update_lock()
    if lock is None:
        log("STATUS an update is already running")
        return 0
    with open(LOG, "w") as out:
        out.write("STATUS getting ready\n")    # at once: the screen waits for a first line
    if not os.path.isfile(os.path.join(ZEROHERO_DIR, "zerohero_core.py")):
        log("RESULT failed 0Hero is not installed")
        return 4
    sys.path.insert(0, ZEROHERO_DIR)
    try:
        import zerohero_core as hero
        if not package_work_running():
            finish_packages(lambda message: log("STATUS " + message))
        if hero.store_busy() and not hero.repair_pending():
            log("RESULT failed the Store has an unfinished transaction")
            return 3
        if not hero.can_sudo():
            log("RESULT failed sudo asks for a password here; updates need it not to")
            return 4
        log("STATUS checking for updates")
        try:
            wanted = wanted_updates(hero, uuids)
        except (AttributeError, KeyError, TypeError, ValueError):   # a 0Hero with a different shape
            wanted = [u for u in hero.find_updates() if u.uuid in uuids]
        if not wanted:
            try:
                build_index()       # the list offered these: it looks again, with what was just learned
            except Exception:
                pass
            log("RESULT ok nothing to update")
            return 0
        total = len(wanted)

        def show(u):
            position = wanted.index(u) + 1
            if u.status == "working":
                log("STATUS %d/%d %s %s" % (position, total, u.title, u.error or "%s -> %s" % (u.have, u.new)))
            elif u.status == "done":
                log("STATUS %d/%d %s updated" % (position, total, u.title))
            elif u.status == "failed":
                log("STATUS %d/%d %s FAILED: %s" % (position, total, u.title, u.error))

        failed = list(hero.run_updates(wanted, show))
        # "Updated" has to mean updated: an install that reported success but left
        # the old version in place is a failure, and is said to be one.
        real = dpkg_versions(u.package for u in wanted)
        for u in wanted:
            now = real.get(u.package)
            if u not in failed and now and newer(u.new, now):
                u.error = "reported done, but version %s is still installed" % now
                failed.append(u)
                log("STATUS %d/%d %s FAILED: %s" % (wanted.index(u) + 1, total, u.title, u.error))
    except Exception as error:   # never leave the launcher waiting on a missing RESULT line
        log("RESULT failed %s" % str(error)[:120])
        return 2
    try:
        build_index()
    except Exception:
        pass
    if failed:
        log("RESULT failed %d of %d failed: %s" % (len(failed), total, ", ".join(u.title for u in failed)))
        return 1
    log("RESULT ok %d updated" % total)
    return 0


def main(argv):
    if len(argv) >= 1 and argv[0] == "index":
        try:
            print("%d entries" % build_index())
        except Exception as error:      # the launcher keeps the index it has
            print("index not rebuilt: %s" % error, file=sys.stderr)
            return 1
        return 0
    if len(argv) >= 2 and argv[0] == "apply":
        if os.environ.get("GROUND0_DETACHED") != "1":
            lock = update_lock()
            if lock is None:                # an update is already running: follow that one
                log("STATUS an update is already running")
                return 0
            with open(LOG, "w") as out:     # written before the hand-over, which can take a
                out.write("STATUS starting\n")    # while on a busy device
            lock.close()
        if hand_over(argv):
            return 0
        return apply_updates(set(argv[1:]))
    if len(argv) >= 1 and argv[0] == "heal":
        if hand_over(argv):
            return 0
        return heal()
    print(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
