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
HEAL_LOG = os.path.join(CACHE, "heal.log")
HEAL_STAMP = os.path.join(CACHE, "heal.stamp")
HEAL_EVERY = 120      # seconds; a healed package may restart the launcher, which asks again
STORE_STATE = os.environ.get("GROUND0_STORE_STATE") or os.path.join(HOME, ".local", "share", "cardputerzero-appstore")
APPS_DIR = os.environ.get("GROUND0_APPS_DIR", "/usr/share/APPLaunch/applications")
REGISTRY_URL = "https://cardputerzero.github.io/generated/registry.json"
REGISTRY_MAX_AGE = 6 * 3600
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


def registry(allow_fetch=True):
    """The store catalog: fresh cache, else a download, else a stale cache, else nothing."""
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
    # The catalog is somebody else's file and may change shape: anything that
    # is not a list of app records is treated as "no catalog", never as an error.
    try:
        data = json.load(open(REGISTRY_CACHE))
    except Exception:
        return []
    apps = data.get("apps", []) if isinstance(data, dict) else data
    return [a for a in apps if isinstance(a, dict)] if isinstance(apps, list) else []


def desktop_fields(path):
    fields = {}
    try:
        for line in open(path, errors="replace"):
            key, sep, value = line.partition("=")
            if sep and key in ("Name", "Exec", "Categories") and key not in fields:
                fields[key] = value.strip()
    except OSError:
        pass
    return fields


def build_index():
    os.makedirs(CACHE, exist_ok=True)
    apps = registry()
    by_uuid, by_pkg = {}, {}
    for a in apps:
        if isinstance(a.get("uuid"), str) and a["uuid"]:
            by_uuid[a["uuid"]] = a
        download = a.get("download")
        package = download.get("package") if isinstance(download, dict) else None
        if isinstance(package, str) and package:    # apps without a package name must not match each other
            by_pkg[package] = a

    store = {}   # desktop path -> (uuid, package, installed version)
    try:
        installed = json.load(open(os.path.join(STORE_STATE, "installed.json")))
    except Exception:
        installed = {}
    if not isinstance(installed, dict):
        installed = {}
    for uuid, meta in installed.items():
        if not isinstance(meta, dict):
            continue
        files = meta.get("files")
        for path in files if isinstance(files, list) else []:
            if isinstance(path, str) and path.endswith(".desktop"):
                store[os.path.realpath(path)] = (str(uuid), record_package(meta), str(meta.get("version") or ""))
    # What is installed is what dpkg says is installed. The Store's own record can
    # lag behind (an update that installed but was never written back), and an app
    # then showed as needing its update for good, however often it was updated.
    real = dpkg_versions(package for _, package, _ in store.values())
    store = {path: (uuid, package, real.get(package) or have) for path, (uuid, package, have) in store.items()}

    lines = []
    for desk in sorted(glob.glob(os.path.join(APPS_DIR, "*.desktop"))):
        f = desktop_fields(desk)
        if not f.get("Exec"):
            continue
        uuid, package, have = store.get(os.path.realpath(desk), ("", "", ""))
        entry = by_uuid.get(uuid) or (by_pkg.get(package) if package else None)
        category, new = "", ""
        if entry:
            categories = entry.get("categories")
            if isinstance(categories, str):
                category = categories
            elif isinstance(categories, list) and categories and isinstance(categories[0], str):
                category = categories[0]
            latest = str(entry.get("version") or "")
            if have and latest and newer(latest, have):
                new = latest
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
    if not cut_short() and not pending:
        return 0
    open(HEAL_STAMP, "w").close()
    finish_packages(note)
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
    """The updates asked for, decided by this helper's own version comparison.

    0Hero's engine installs them, but its own list is not used to choose: 0Hero
    1.0.0 reads "0.1.0-rev10" and "0.1.0-rev11" as the same version, so an app
    whose new version differs only in such a suffix stayed in the Updates list
    for good ("nothing to update").
    """
    installed = hero.installed_apps()
    apps = hero.registry_apps()
    by_uuid = {a["uuid"]: a for a in apps if a.get("uuid")}
    by_package = {(a.get("download") or {}).get("package"): a for a in apps}
    found = []
    for uuid, (package, have) in installed.items():
        app = by_uuid.get(uuid) or by_package.get(package)
        if not app or not app.get("uuid") or not app.get("version"):
            continue
        if app["uuid"] not in uuids and uuid not in uuids:
            continue
        if newer(app["version"], have):
            found.append(hero.Update(app["uuid"], app.get("title") or package, package, have, app["version"]))
    own = getattr(hero, "SELF_PACKAGE", "")
    found.sort(key=lambda u: (u.package == own, u.title.lower()))   # 0Hero itself last
    return found


def apply_updates(uuids):
    os.makedirs(CACHE, exist_ok=True)
    open(LOG, "w").close()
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
            log("RESULT failed needs passwordless sudo")
            return 4
        log("STATUS checking for updates")
        try:
            wanted = wanted_updates(hero, uuids)
        except (AttributeError, KeyError, TypeError, ValueError):   # a 0Hero with a different shape
            wanted = [u for u in hero.find_updates() if u.uuid in uuids]
        if not wanted:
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

        failed = hero.run_updates(wanted, show)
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
