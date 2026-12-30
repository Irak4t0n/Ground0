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

Where sudo asks for a password, "apply" writes "ASK password" to the update log
and stops; the launcher asks for it and runs "apply --password-stdin UUID...",
with the password as the first line of standard input. It is never put on a
command line, in a file or in the environment.

While "heal" (or "apply") finishes an install that was cut short it keeps
~/.cache/ground0/repair locked, with the names of the apps in it. The home
screen shows them for as long as the lock is held; an "apply" started meanwhile
waits for it. A simulated apt run (`apt-get -s`, as update checkers use) is not
an install and is not waited for.

"apply" and "heal" hand themselves to a systemd unit of their own. An update
runs underneath the launcher, and some packages restart the launcher from
their install script; systemd would then kill the install together with the
launcher and leave the package half set up and the Store locked. In its own
unit the work carries on whatever happens to the launcher.
"""
import fcntl
import functools
import json
import os
import re
import stat
import sys
import time


class _Later:
    """A standard module that is loaded when it is first used. On a Cardputer Zero
    loading subprocess, shutil and threading takes about a tenth of a second, and
    most runs of this helper (the list is up to date, nothing needs healing) end
    without starting a program or a thread."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, attribute):
        module = __import__(self._name)
        globals()[self._name] = module          # the real one from now on
        return getattr(module, attribute)


subprocess = _Later("subprocess")
shutil = _Later("shutil")
threading = _Later("threading")

HOME = os.path.expanduser("~")
CACHE = os.environ.get("GROUND0_CACHE_DIR") or os.path.join(HOME, ".cache", "ground0")
INDEX = os.path.join(CACHE, "index.tsv")
REGISTRY_CACHE = os.path.join(CACHE, "registry.json")
LOG = os.path.join(CACHE, "update.log")
LOCK = os.path.join(CACHE, "update.lock")
PID = os.path.join(CACHE, "update.pid")      # which process the update is: the home screen checks that it lives
CATALOG_LOCK = os.path.join(CACHE, "catalog.lock")   # held while the Store refreshes its catalog
VERSION = re.compile(r"(\d+:)?\d[A-Za-z0-9.+~-]*")       # what dpkg takes as a version
HEAL_LOG = os.path.join(CACHE, "heal.log")
HEAL_STAMP = os.path.join(CACHE, "heal.stamp")
HEAL_EVERY = 120      # seconds; a healed package may restart the launcher, which asks again
HEAL_TRIES = 3        # a package that still will not finish after this many starts is left alone
HEAL_WAIT = 900       # seconds the repair waits for somebody else's install to end
HEAL_PAUSE = 5.0
REPAIR = os.path.join(CACHE, "repair")    # what is being finished now; locked for as long as it is
FINISH_LIMIT = 3600   # seconds an install script may take to finish (one was seen to need nine minutes)
WAIT_LIMIT = 3600     # seconds an update waits for an install that is being finished
WAIT_PAUSE = 3.0
TIMES = os.path.join(CACHE, "install-times.json")     # how long each package took to install here
SLOW = 150            # seconds; a package that takes longer goes to the end of a batch
SLOW_KNOWN = {"flint": 360}   # measured on a Cardputer Zero: its install script builds a Python environment
STORE_STATE = os.environ.get("GROUND0_STORE_STATE") or os.path.join(HOME, ".local", "share", "cardputerzero-appstore")
APPS_DIR = os.environ.get("GROUND0_APPS_DIR", "/usr/share/APPLaunch/applications")
REGISTRY_URL = "https://cardputerzero.github.io/generated/registry.json"
REGISTRY_MAX_AGE = 6 * 3600
REGISTRY_LIMIT = 16 * 1024 * 1024     # bytes; the catalog is a few megabytes
STORE_BIN = os.environ.get("GROUND0_STORE_BIN") or "/usr/share/APPLaunch/bin/M5CardputerZero-AppStore"
STORE_CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache"), "cardputerzero-appstore")
ZEROHERO_DIR = os.environ.get("GROUND0_ZEROHERO_DIR") or "/usr/share/APPLaunch/apps/zerohero"

# How this helper starts itself again. -S: without Python's site set-up, which this
# file and 0Hero's engine do not use (standard library only) and which costs about
# 50 ms on a Cardputer Zero every time.
PYTHON = [sys.executable or "python3", "-S"]

DESKTOP_CATEGORY = [  # first match wins
    ("Game", "Games"), ("Emulator", "Emulators"), ("AudioVideo", "Media"), ("Audio", "Media"),
    ("Video", "Media"), ("Network", "Radio & Comms"), ("Development", "Development"),
    ("Education", "Education"), ("Security", "Security"), ("Settings", "System Tools"),
    ("System", "System Tools"), ("Utility", "System Tools"),
]


def plain(text, limit=200):
    """One line of ordinary text out of what a catalog, a package or another program
    handed over. A title is somebody else's text: with a line break in it, it could
    write a line of its own into the update log ("RESULT ok", "ASK password"), which
    the home screen would act on; with control codes in it, it could redraw a
    terminal. Anything that is not a printable character becomes a blank."""
    cleaned = "".join(c if c.isprintable() else " " for c in str(text))
    return " ".join(cleaned.split())[:limit]


def vtuple(v):
    """A version as numbers, for comparing: "1.0" equals "1.0.0", "0.6.24-rev2" is newer than "-rev1"."""
    parts = []
    for piece in re.split(r"[.\-+~_:]", str(v)):
        digits = re.search(r"\d+", piece)
        parts.append(int(digits.group()) if digits else 0)
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


# ---- answers that are kept until the file they came from changes ----------------
#
# Building the index means reading two large catalogs (megabytes of JSON of which a
# few fields per app are used) and asking dpkg twice. On a Cardputer Zero that was
# most of the second it took, and tens of megabytes of memory on a device with
# 350. Each answer is therefore kept next to the index, together with a stamp of
# the file it was worked out from (which file, its size, when it was written), and
# used again only while that stamp is the same. Nothing is ever assumed to be
# unchanged: the stamp is looked at every time.
#
# A file written a moment ago is not trusted that far. File times move in steps of
# a few milliseconds, so two writes of the same size in quick succession could
# carry the same stamp; an answer is kept only for a file that has been left alone
# for SETTLE seconds, and any later write then carries a later time.
KEPT = 1                  # raise when what is kept changes shape
SETTLE = 2.0


def stamp_of(*paths):
    """A stamp that changes whenever one of those files or folders does; None when
    one is missing or was written within the last SETTLE seconds."""
    stamp = [KEPT]
    try:
        for path in paths:
            found = os.stat(path)
            if abs(time.time() - found.st_mtime) < SETTLE:
                return None
            stamp += [found.st_ino, found.st_size, found.st_mtime_ns]
    except OSError:
        return None
    return stamp


def kept(name, stamp):
    """What was kept under `name` for exactly this stamp, else None."""
    if stamp is None:
        return None
    try:
        with open(os.path.join(CACHE, name), encoding="utf-8") as source:
            data = json.load(source)
    except (OSError, ValueError):
        return None
    return data.get("value") if isinstance(data, dict) and data.get("stamp") == stamp else None


def keep(name, stamp, value):
    """Keep `value` under `name` for this stamp. Never an error: it is only a saving."""
    if stamp is None:
        return
    path = os.path.join(CACHE, name)
    try:
        os.makedirs(CACHE, exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as out:
            json.dump({"stamp": stamp, "value": value}, out)
        os.replace(path + ".part", path)
    except (OSError, ValueError, TypeError):
        pass


DPKG_DIR = "/var/lib/dpkg"
_dpkg = {"stamp": None, "versions": {}, "owners": {}}


def dpkg_stamp():
    """The state of dpkg's records: its list of packages, its notes of work under way
    and its lists of files. None while they are changing or cannot be seen."""
    return stamp_of(os.path.join(DPKG_DIR, "status"), os.path.join(DPKG_DIR, "updates"), os.path.join(DPKG_DIR, "info"))


def dpkg_known():
    """What has been learned from dpkg since its records last changed: {"versions":
    {package: version, "" if not installed}, "owners": {path: package, "" if none}}.
    None while its records are changing, so that nothing is taken from memory then."""
    stamp = dpkg_stamp()
    if stamp is None:
        return None
    if _dpkg["stamp"] != stamp:
        value = kept("dpkg.json", stamp)
        good = (isinstance(value, dict) and all(
            isinstance(value.get(part), dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in value[part].items())
            for part in ("versions", "owners")))
        _dpkg.update(stamp=stamp, versions=dict(value["versions"]) if good else {}, owners=dict(value["owners"]) if good else {})
    return _dpkg


def ask_dpkg_versions(packages):
    """{package: version} straight from dpkg; None when it could not be asked."""
    try:
        r = subprocess.run(["dpkg-query", "-W", "-f=${Package}\\t${Version}\\t${db:Status-Abbrev}\\n"] + packages,
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    found = {}
    for line in r.stdout.splitlines():
        name, _, rest = line.partition("\t")
        version, _, state = rest.partition("\t")
        if name and version and state.startswith("ii"):
            found[name] = version
    return found


def ask_dpkg_owners(paths):
    """{path: package} straight from dpkg; None when it could not be asked."""
    try:
        r = subprocess.run(["dpkg-query", "-S"] + paths, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    found = {}
    for line in r.stdout.splitlines():
        owner, _, path = line.partition(": ")
        if path in paths and re.fullmatch(r"[a-z0-9][a-z0-9+.\-]*(:[a-z0-9\-]+)?", owner):
            found[path] = owner.split(":")[0]
    return found


def _dpkg_answers(part, wanted, ask):
    wanted = sorted({w for w in wanted if w})
    if not wanted:
        return {}
    known = dpkg_known()
    if known is None:
        return ask(wanted) or {}
    stamp = known["stamp"]
    missing = [w for w in wanted if w not in known[part]]
    if missing:
        answers = ask(missing)
        still = dpkg_known()
        if still is None or still["stamp"] != stamp:    # dpkg's records changed while it was asked:
            return ask(wanted) or {}                    # nothing remembered counts, and nothing is kept
        if answers is not None:
            known[part].update({w: answers.get(w, "") for w in missing})
            keep("dpkg.json", stamp, {"versions": known["versions"], "owners": known["owners"]})
    return {w: known[part][w] for w in wanted if known[part].get(w)}


def dpkg_versions(packages):
    """{package: version} for the packages dpkg has fully installed."""
    return _dpkg_answers("versions", packages, ask_dpkg_versions)


def dpkg_owners(paths):
    """{path: package} for the files dpkg installed, one package each."""
    return _dpkg_answers("owners", paths, ask_dpkg_owners)


def _order(c):
    """Where dpkg sorts one character of a version: "~" before everything, even
    the end of the text; then the end and digits; then letters; then the rest."""
    if c == "~":
        return -1
    if c == "" or c in "0123456789":
        return 0
    return ord(c) if c.isascii() and c.isalpha() else ord(c) + 256


def _compare_part(a, b):
    """Compare two upstream versions or two revisions as dpkg does: stretches
    without digits character by character, stretches of digits as numbers."""
    i = j = 0
    while i < len(a) or j < len(b):
        while (i < len(a) and a[i] not in "0123456789") or (j < len(b) and b[j] not in "0123456789"):
            x, y = _order(a[i:i + 1]), _order(b[j:j + 1])
            if x != y:
                return -1 if x < y else 1
            i, j = i + 1, j + 1
        start_a, start_b = i, j
        while i < len(a) and a[i] in "0123456789":
            i += 1
        while j < len(b) and b[j] in "0123456789":
            j += 1
        x, y = int(a[start_a:i] or 0), int(b[start_b:j] or 0)
        if x != y:
            return -1 if x < y else 1
    return 0


def _version_parts(v):
    """(epoch, upstream version, revision) of a Debian version."""
    epoch, colon, rest = v.partition(":")
    if not colon:
        epoch, rest = "0", v
    upstream, hyphen, revision = rest.rpartition("-")
    return (int(epoch), upstream, revision) if hyphen else (int(epoch), rest, "")


def _spelling(v):
    """A version as its package file's name may spell it, so that one version
    written two ways is never taken for an update: "2.0" for "2.0.0", and
    "0.0.2.dev0" for "0.0.2~dev0" (DOOM Zero's file name against its catalog entry)."""
    parts = v.replace("~", ".").split(".")
    while parts and parts[-1] == "0":
        parts.pop()
    return parts


@functools.lru_cache(maxsize=None)
def newer(new, have):
    """True when version `new` is later than `have`, by dpkg's own rules ("0.0.2~dev0"
    and "0.0.2.dev0" are not the same thing to dpkg, and it is dpkg that installs).

    The rules are applied here, not by running `dpkg --compare-versions`: building
    the list asked that once for every app with an update, about 30 ms each on a
    Cardputer Zero. The tests hold this against dpkg itself."""
    new, have = str(new).strip(), str(have).strip()
    if not new or not have or new == have:
        return False
    if _spelling(new) == _spelling(have):
        return False
    if not (VERSION.fullmatch(new) and VERSION.fullmatch(have)):
        return vtuple(new) > vtuple(have)       # not a version dpkg would accept: by its numbers
    a, b = _version_parts(new), _version_parts(have)
    if a[0] != b[0]:
        return a[0] > b[0]
    return (_compare_part(a[1], b[1]) or _compare_part(a[2], b[2])) > 0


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


SLIM = ("uuid", "version", "categories", "title")


def as_text(value):
    """A string that parse_catalog read byte for byte, as the UTF-8 text it is."""
    if isinstance(value, str):
        try:
            return value.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value            # written with \u escapes, or not UTF-8: as it came
    if isinstance(value, list):
        return [as_text(v) for v in value]
    return value


def app_only(record):
    """An app's catalog record with only the fields Ground0 uses."""
    if "uuid" not in record:
        return record
    entry = {key: as_text(record[key]) for key in SLIM if key in record}
    download = record.get("download")
    if isinstance(download, dict) and "package" in download:
        entry["download"] = {"package": as_text(download["package"])}
    return entry


def parse_catalog(raw):
    """A catalog file's content (bytes) as Python data, each app cut down to the
    fields used, in little memory.

    A catalog is megabytes of descriptions in several languages. Read the usual way
    it cost 30 MB and more on a device with 400: Python keeps text that has one
    emoji in it at four bytes a character, and every description became an object.
    So the bytes are looked at one byte a character (JSON's own punctuation is ASCII
    either way), an app's other fields are dropped as soon as they are read, and the
    few strings kept are turned back into text."""
    return json.loads(bytes(raw).decode("latin-1"), object_hook=app_only)


def read_catalog(path):
    """The app records in the catalog file at `path` (see catalog_apps), cut down to
    what is used. Raises what reading or parsing it raises."""
    stamp = stamp_of(path)
    name = "slim-" + os.path.basename(path)
    apps = kept(name, stamp)
    if isinstance(apps, list) and all(isinstance(a, dict) for a in apps):
        return apps
    with open(path, "rb") as source:
        apps = catalog_apps(parse_catalog(source.read()))
    if stamp is not None and stamp == stamp_of(path):
        keep(name, stamp, apps)
    return apps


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
            # HTTPS only, also after a redirect, and no more than the catalog can
            # reasonably be: a server that answers with something endless must not be
            # able to fill the card or the memory of a 350 MB device.
            subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                            "--max-filesize", str(REGISTRY_LIMIT), "--retry", "2", "--max-time", "40",
                            "-o", tmp, REGISTRY_URL],
                           check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.getsize(tmp) > REGISTRY_LIMIT:
                raise ValueError("catalog too large")
            with open(tmp, encoding="utf-8", errors="replace") as source:
                if not catalog_apps(json.load(source)):     # truncated, or not a catalog at all
                    raise ValueError("not a catalog")
            os.replace(tmp, REGISTRY_CACHE)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
    try:
        return read_catalog(REGISTRY_CACHE)
    except Exception:
        return []


def store_catalog_files():
    """The Store's cached catalogs: registry-<server>.json, one per server it has used."""
    try:
        names = os.listdir(STORE_CACHE)
    except OSError:
        return []
    return [os.path.join(STORE_CACHE, n) for n in names if n.startswith("registry-") and n.endswith(".json")]


def store_catalog():
    """The catalog the Store itself is using, or None when it has none yet.

    The Store installs what its own catalog lists, and that catalog can differ
    from the public one: it keeps a copy per server (Auto, Default, CN) and
    refreshes it only when asked. The copy it refreshed last is the one it looks
    apps up in."""
    files = store_catalog_files()
    try:
        files.sort(key=os.path.getmtime, reverse=True)
    except OSError:
        return None
    for path in files:
        try:
            apps = read_catalog(path)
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


def launcher_entries():
    """The launcher's entries (*.desktop; hidden files are not entries), in name order."""
    try:
        names = os.listdir(APPS_DIR)
    except OSError:
        return []
    return [os.path.join(APPS_DIR, n) for n in sorted(names) if n.endswith(".desktop") and not n.startswith(".")]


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
            behind = max(os.path.getmtime(f) for f in store_catalog_files()) \
                < os.path.getmtime(REGISTRY_CACHE)
        except (OSError, ValueError):
            behind = False
        if behind:
            sync_store()
            store = Catalog(store_catalog() or [])

    lines = []
    for desk in launcher_entries():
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
        # Exec is matched to the launcher's own reading character for character, so only
        # what would break the line is taken out of it. The rest is text to show.
        exec_line = f["Exec"].replace("\t", " ").replace("\n", " ").replace("\r", " ")
        lines.append("\t".join([exec_line] + [plain(x) for x in (category, uuid, have, new, f.get("Name", ""))]))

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
    """One message, one line: the home screen reads this file a line at a time and
    acts on how a line begins (see plain())."""
    try:
        with open(LOG, "a") as out:
            out.write(plain(message, 400) + "\n")
    except OSError:     # a full or read-only card: the update's own work decides how it ends
        pass


SECRET_WAIT = 30          # seconds the two ends of a hand-over wait for each other


def send_secret(path, secret):
    """Write `secret` into the named pipe at `path` once the other end is reading."""
    end = time.time() + SECRET_WAIT
    while time.time() < end:
        try:
            pipe = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:             # nobody is reading yet
            time.sleep(0.05)
            continue
        try:
            os.write(pipe, (secret + "\n").encode("utf-8"))
        except OSError:
            return False
        finally:
            os.close(pipe)
        return True
    return False


def receive_secret():
    """The password the launcher handed over, when there is one waiting; else None.

    It comes through a named pipe in the user's own runtime folder, which only that
    user can open: a pipe keeps nothing, so it is never stored anywhere."""
    path = os.environ.pop("GROUND0_AUTH", "")
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not path or not runtime or os.path.dirname(path) != runtime.rstrip("/"):
        return None
    try:
        found = os.lstat(path)
        if not stat.S_ISFIFO(found.st_mode) or found.st_uid != os.getuid():
            return None
        pipe = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    data = b""
    end = time.time() + SECRET_WAIT
    try:
        while time.time() < end and len(data) < 1024:
            try:
                chunk = os.read(pipe, 1024)
            except BlockingIOError:
                chunk = None
            if chunk:
                data += chunk
                if data.endswith(b"\n"):
                    break
            elif chunk == b"" and data:
                break
            else:
                time.sleep(0.05)
    finally:
        os.close(pipe)
        try:
            os.unlink(path)
        except OSError:
            pass
    return data.decode("utf-8", "replace").rstrip("\n") if data else None


def hand_over(arguments, secret=None):
    """Start this helper again in a systemd unit of its own. True when that worked.

    `secret` is passed to it through a named pipe (see receive_secret)."""
    if os.environ.get("GROUND0_DETACHED") == "1":
        return False
    runner = shutil.which("systemd-run")
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").rstrip("/")
    if not runner or not runtime:
        return False
    command = [runner, "--user", "--quiet", "--collect", "--setenv=GROUND0_DETACHED=1"]
    for name in ("GROUND0_CACHE_DIR", "GROUND0_STORE_STATE", "GROUND0_APPS_DIR", "GROUND0_ZEROHERO_DIR"):
        if os.environ.get(name):
            command.append("--setenv=%s=%s" % (name, os.environ[name]))
    pipe = None
    try:
        if secret is not None:
            pipe = os.path.join(runtime, "ground0-auth-%d" % os.getpid())
            if os.path.lexists(pipe):
                os.unlink(pipe)
            os.mkfifo(pipe, 0o600)
            command.append("--setenv=GROUND0_AUTH=" + pipe)
        command += PYTHON + [os.path.abspath(__file__)] + list(arguments)
        started = subprocess.run(command, timeout=20, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL).returncode == 0
        if started and pipe:
            send_secret(pipe, secret)       # if this fails, the update reports that it got none
        return started
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        if pipe:
            try:
                os.unlink(pipe)
            except OSError:
                pass


def can_sudo():
    """True when sudo runs a command for this process without asking for a password."""
    try:
        return subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def authenticate(password):
    """Have sudo check `password`. "" when it now runs commands for this process without
    asking; else "wrong", "refused" (this account may not use sudo) or "again" (sudo
    is set to ask every single time).

    With no terminal, sudo remembers a checked password for the process that started
    it, for a few minutes: that is this process. 0Hero's engine runs inside it, so the
    engine's own "sudo -n" commands are covered, and no other program is."""
    if can_sudo():          # it does not ask after all ("sudo -v" would still want a
        return ""           # password on an account with both kinds of rule)
    try:
        check = subprocess.run(["sudo", "-S", "-p", "", "-v"], input=password + "\n", capture_output=True,
                               text=True, timeout=60, env=dict(os.environ, LC_ALL="C"))
    except (OSError, subprocess.SubprocessError):
        return "refused"
    if check.returncode != 0:
        said = (check.stderr or "").lower()
        refused = "may not run sudo" in said or "not in the sudoers" in said or "not allowed" in said
        return "refused" if refused else "wrong"
    return "" if can_sudo() else "again"


def forget_sudo():
    """Drop what sudo remembers for this process."""
    try:
        subprocess.run(["sudo", "-k"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def keep_sudo(stop, every=120):
    """Until `stop` is set, keep sudo's memory of the password from running out while
    one long install is under way (each use counts as fresh for a few more minutes)."""
    while not stop.wait(every):
        try:
            subprocess.run(["sudo", "-n", "-v"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass


APT_CHANGES = {"install", "reinstall", "upgrade", "full-upgrade", "dist-upgrade", "remove", "purge",
               "autoremove", "auto-remove", "autopurge", "build-dep", "satisfy", "source", "dselect-upgrade"}
APT_PRETENDS = {"-s", "--simulate", "--just-print", "--dry-run", "--recon", "--no-act"}


def apt_changes(arguments):
    """True when this apt command line installs or removes something. A simulation
    (`apt-get -s upgrade`, which an update checker may run for minutes after every
    start and after every install) and a listing change nothing and hold no lock."""
    words = arguments[1:]
    if APT_PRETENDS.intersection(words) or any(re.fullmatch(r"-[A-Za-z]*s[A-Za-z]*", w) for w in words):
        return False
    return bool(APT_CHANGES.intersection(w for w in words if not w.startswith("-")))


def command_line(pid):
    try:
        with open("/proc/%s/cmdline" % pid, "rb") as source:
            return [part.decode("utf-8", "replace") for part in source.read().split(b"\0") if part]
    except OSError:
        return []           # it has ended


def package_work_running():
    """True while dpkg or apt is installing: somebody else's install is not ours to finish."""
    for name in ("dpkg", "apt", "apt-get"):
        try:
            found = subprocess.run(["pgrep", "-x", name], capture_output=True, text=True, timeout=10).stdout.split()
        except (OSError, subprocess.SubprocessError):
            continue
        for pid in found:
            if name == "dpkg":
                return True
            arguments = command_line(pid)
            if arguments and apt_changes(arguments):
                return True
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
    """Packages dpkg left unpacked or half configured (an install that was interrupted).

    Asked of dpkg once for each state of its records: this runs at every start of the
    home screen, and nearly always the answer is the one from last time."""
    stamp = None
    if listing is None:
        stamp = dpkg_stamp()
        names = kept("unfinished.json", stamp)
        if isinstance(names, list) and all(isinstance(n, str) for n in names):
            return names
        try:
            listing = subprocess.run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}\t${Package}\n"],
                                     capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return []
        if listing.returncode != 0:
            stamp = None                # not an answer to keep
        listing = listing.stdout
    names = []
    for line in listing.splitlines():
        state, _, name = line.partition("\t")
        if len(state) >= 2 and state[1] in ("U", "F") and name.strip():
            names.append(name.strip())
    if stamp is not None and stamp == dpkg_stamp():
        keep("unfinished.json", stamp, names)
    return names


def pending_install():
    """True when the Store has an unfinished install on record that is not just starting
    (a record only seconds old belongs to an install that is still under way)."""
    try:
        return time.time() - os.path.getmtime(os.path.join(STORE_STATE, "pending-package.json")) > 60
    except OSError:
        return False


def nothing_to_heal():
    """True when no install was cut short. Cheap: looked at before anything else is
    started, since at nearly every start of the home screen this is the whole job."""
    return not pending_install() and not cut_short()


def titles_of(packages):
    """What the user knows those packages as: the names their apps go by in the catalog."""
    names = []
    try:
        known = Catalog(registry(allow_fetch=False)).by_package
    except Exception:
        known = {}
    for package in packages:
        title = known.get(package, {}).get("title")
        title = plain(title, 24) if isinstance(title, str) else ""
        names.append(title or plain(package, 24))
    return names


def repair_open(names):
    """Say what is being finished, for the home screen and for an update started
    meanwhile. The file is locked for as long as the work goes on and the lock is
    what is looked at: unlike a file, a lock cannot be left behind by a power cut.
    None when another run of this helper is already finishing something."""
    os.makedirs(CACHE, exist_ok=True)
    handle = open(REPAIR, "a+")
    for attempt in range(5):        # a reader holds it for an instant while it looks
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            time.sleep(0.2)
    else:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(", ".join(names) + "\n")
    handle.flush()
    return handle


def repair_close(handle):
    try:
        handle.seek(0)
        handle.truncate()
    except OSError:
        pass
    handle.close()


def repair_running():
    """What another run of this helper is finishing right now ("Flint"), or ""."""
    try:
        handle = open(REPAIR)
    except OSError:
        return ""
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return " ".join(handle.readline(200).split()) or "an app"
    return ""


def install_times():
    """Seconds each package took to install on this device the last time."""
    try:
        with open(TIMES) as source:
            times = json.load(source)
    except (OSError, ValueError):
        return {}
    if not isinstance(times, dict):
        return {}
    return {k: v for k, v in times.items() if isinstance(k, str) and isinstance(v, (int, float)) and v >= 0}


def remember_time(package, seconds, at_least=False):
    """Keep how long that package took. `at_least` for an install that did not get to
    its end: it is known to take that long or longer, so a longer time on record stays."""
    times = install_times()
    seconds = int(seconds)
    if at_least and times.get(package, 0) >= seconds:
        return
    times[package] = seconds
    try:
        os.makedirs(CACHE, exist_ok=True)
        with open(TIMES + ".new", "w") as out:
            json.dump(times, out)
        os.replace(TIMES + ".new", TIMES)
    except OSError:
        pass


def slowness(package, times=None):
    """0 for a package that installs in ordinary time, else the seconds it is known to
    need: learned on this device, or measured elsewhere for the few in SLOW_KNOWN."""
    times = install_times() if times is None else times
    seconds = times.get(package, SLOW_KNOWN.get(package, 0))
    return int(seconds) if seconds >= SLOW else 0


def finish_packages(note=lambda message: None):
    """Finish what an interrupted install left behind. True when nothing is left half done."""
    names = cut_short()
    if not names:
        return True
    titles = titles_of(names)
    marker = repair_open(titles)
    if marker is None:
        return False            # another run of this helper is finishing them right now
    try:
        note("finishing %s" % ", ".join(names))
        environment = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
        started = time.time()
        try:
            subprocess.run(["sudo", "-n", "dpkg", "--configure"] + names, env=environment, timeout=FINISH_LIMIT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
        left = cut_short()
        for name in names:      # an install that had to be finished here is one to do last next time
            if name not in left:
                remember_time(name, max(time.time() - started, SLOW), at_least=True)
        if left:
            note("still unfinished: %s" % ", ".join(left))
        return not left
    finally:
        repair_close(marker)


def brief(names):
    """Those names in the room one line of the screen has."""
    text = ", ".join(names)
    return text if len(text) <= 22 or len(names) < 2 else "%s +%d" % (names[0], len(names) - 1)


def being_finished():
    """What is being finished right now ("Flint"), by this helper's own repair or by
    somebody else's dpkg; "" when nothing is."""
    what = repair_running()
    if not what and package_work_running():
        names = cut_short()
        if names or pending_install():
            what = brief(titles_of(names)) or "an app"
    return what


def wait_for_repair(say):
    """An install that was cut short is being finished right now: wait for it and say
    what for. An update started in those minutes used to fail with "the Store has an
    unfinished transaction", which told the user nothing and invited switching the
    device off in the middle of it. Returns "" once nothing is being finished, else
    what still was when the waiting ran out."""
    end = time.time() + WAIT_LIMIT
    told = None
    while True:
        what = being_finished()
        if not what or time.time() >= end:
            return what
        message = "Finishing %s first - don't switch off" % what
        if message != told:
            say(message)
            told = message
        time.sleep(WAIT_PAUSE)


def finish_first(say):
    """Before an update: see an install that was cut short through to its end, here or
    by waiting for whoever is at it. Returns "" when none is under way any more, else
    what still is."""
    busy = wait_for_repair(say)
    if busy:
        return busy
    names = cut_short()
    if names and not package_work_running():
        say("Finishing %s first - don't switch off" % brief(titles_of(names)))
        finish_packages()
        return wait_for_repair(say)     # another run got to them first: that one is waited for
    return ""


def heal():
    """Run at launcher start: put right an install that was cut short, without being asked."""
    os.makedirs(CACHE, exist_ok=True)
    if nothing_to_heal():
        return 0
    try:
        if time.time() - os.path.getmtime(HEAL_STAMP) < HEAL_EVERY:
            return 0
    except OSError:
        pass

    def note(message):
        with open(HEAL_LOG, "a") as out:
            out.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))

    # Somebody else is installing: theirs to finish. This used to end here, and the
    # next look was at the next start of the home screen; a device that was left on
    # then stayed locked. Now it waits, one waiter at a time, and looks again.
    if package_work_running() or store_work_running():
        waiter = open(os.path.join(CACHE, "heal.lock"), "w")
        try:
            fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            waiter.close()
            return 0
        with waiter:
            end = time.time() + HEAL_WAIT
            while package_work_running() or store_work_running():
                if time.time() >= end:
                    return 0
                time.sleep(HEAL_PAUSE)
            if nothing_to_heal():
                return 0
            note("another install has ended and left something unfinished")

    pending = pending_install()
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
            title = app.get("title")
            title = plain(title, 60) if isinstance(title, str) else ""
            found[app["uuid"]] = hero.Update(app["uuid"], title or package, package, have, new)
    own = getattr(hero, "SELF_PACKAGE", "")
    # 0Hero itself last. Before it, the apps known to take minutes (see slowness()):
    # the quick ones are then done whatever happens during a long install, and the
    # long one is what the screen shows at the point where patience runs out.
    times = install_times()
    return sorted(found.values(), key=lambda u: (u.package == own, slowness(u.package, times), u.title.lower()))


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


def note_pid():
    """Say which process the update is. The home screen looks whether it still
    lives, so an update that was stopped (out of memory, a kill) is not waited
    for until the twenty minutes of silence are over."""
    with open(PID + ".part", "w") as out:
        out.write("%d\n" % os.getpid())
    os.replace(PID + ".part", PID)


def apply_updates(uuids, password=None):
    """Update those apps. `password` is the user's, for an account where sudo asks."""
    if password is None:
        return run_updates(uuids)
    stop = threading.Event()
    try:
        return run_updates(uuids, password, lambda: threading.Thread(target=keep_sudo, args=(stop,), daemon=True).start())
    finally:
        stop.set()
        forget_sudo()


def run_updates(uuids, password=None, authenticated=lambda: None):
    os.makedirs(CACHE, exist_ok=True)
    # One update at a time. A second one (asked for after Esc, or by a launcher that
    # restarted while the first was still running) leaves the log alone: the screen
    # then simply follows the update that is already under way.
    lock = update_lock()
    if lock is None:
        log("STATUS an update is already running")
        return 0
    try:
        note_pid()
        with open(LOG, "w") as out:
            out.write("STATUS getting ready\n")    # at once: the screen waits for a first line
    except OSError as error:
        # Nothing can be reported through a log that cannot be written; an update
        # would not get far on such a card either.
        print("update not started: %s" % error, file=sys.stderr)
        return 5
    if not os.path.isfile(os.path.join(ZEROHERO_DIR, "zerohero_core.py")):
        log("RESULT failed 0Hero is not installed")
        return 4
    if password is not None:
        problem = authenticate(password)
        if problem == "wrong":
            log("ASK password wrong")       # the launcher asks again
            return 4
        if problem:
            log("RESULT failed " + ("this account may not use sudo" if problem == "refused" else
                                    "sudo here asks for the password every time; updates cannot run that way"))
            return 4
        authenticated()
    sys.path.insert(0, ZEROHERO_DIR)
    try:
        import zerohero_core as hero
        say = lambda message: log("STATUS " + message)
        busy = finish_first(say)
        if busy:
            log("RESULT failed %s is still installing; try again in a few minutes" % busy)
            return 3
        if hero.store_busy() and not hero.repair_pending():
            left = brief(titles_of(cut_short()))
            log("RESULT failed " + ("the install of %s could not be finished" % left if left
                                    else "the Store has an unfinished transaction"))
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
        times = install_times()
        started = {}

        def show(u):
            position = wanted.index(u) + 1
            if u.status == "working":
                started.setdefault(u.package, time.time())
                slow = slowness(u.package, times)
                log("STATUS %d/%d %s %s%s" % (position, total, u.title, u.error or "%s -> %s" % (u.have, u.new),
                                              " (~%d min)" % max(2, round(slow / 60.0)) if slow else ""))
            elif u.status in ("done", "failed"):
                if u.package in started:
                    # A failure still says how long it takes at least (a time limit, a power cut).
                    remember_time(u.package, time.time() - started.pop(u.package), at_least=u.status == "failed")
                if u.status == "done":
                    log("STATUS %d/%d %s updated" % (position, total, u.title))
                else:
                    log("STATUS %d/%d %s FAILED: %s" % (position, total, u.title, u.error))

        failed = list(hero.run_updates(wanted, show))
        # An install script that ran out of time leaves its package half set up and
        # every later update refused: finish it now rather than at the next start.
        if failed and cut_short() and not package_work_running():
            say("Finishing %s - don't switch off" % brief(titles_of(cut_short())))
            if finish_packages() and hero.store_busy():
                hero.repair_pending()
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


def utf8_text():
    """Start again reading and writing text as UTF-8 if this system would use something else.

    Launcher entries, the Store's files and the index are UTF-8 whatever language the
    system is set to. Python goes by the system's encoding instead, and under an older
    one (EUC-JP, Big5, GB2312, EUC-KR...) the index could not be written at all. Its
    UTF-8 mode can only be chosen at start, and covers 0Hero's engine as well."""
    if sys.flags.utf8_mode or not sys.executable:
        return
    # Python names the system's text encoding here (it is what it uses for file names).
    if sys.getfilesystemencoding().lower().replace("-", "").replace("_", "") == "utf8":
        return
    try:
        os.execv(sys.executable, PYTHON + ["-X", "utf8", os.path.abspath(__file__)] + sys.argv[1:])
    except OSError:
        pass        # carry on as we are


def main(argv):
    utf8_text()
    if len(argv) >= 1 and argv[0] == "index":
        try:
            print("%d entries" % build_index())
        except Exception as error:      # the launcher keeps the index it has
            print("index not rebuilt: %s" % error, file=sys.stderr)
            return 1
        return 0
    if len(argv) >= 2 and argv[0] == "apply":
        password = None
        if argv[1] == "--password-stdin":
            password = sys.stdin.readline(1024).rstrip("\n")
            argv = [argv[0]] + argv[2:]
        if os.environ.get("GROUND0_DETACHED") == "1":
            password = receive_secret()
        else:
            try:
                lock = update_lock()
            except OSError as error:        # the card cannot be written: say so and stop
                print("update not started: %s" % error, file=sys.stderr)
                return 5
            if lock is None:                # an update is already running: follow that one
                log("STATUS an update is already running")
                return 0
            try:
                note_pid()
                with open(LOG, "w") as out:     # written before the hand-over, which can take a
                    out.write("STATUS starting\n")    # while on a busy device
            except OSError as error:
                print("update not started: %s" % error, file=sys.stderr)
                return 5
            finally:
                lock.close()
            if password is None and not can_sudo():
                if not os.path.isfile(os.path.join(ZEROHERO_DIR, "zerohero_core.py")):
                    log("RESULT failed 0Hero is not installed")     # no password would help
                    return 4
                log("ASK password")         # the launcher asks for it and starts this again
                return 0
        if len(argv) < 2:
            return 64
        try:
            if hand_over(argv, password):
                return 0
            return apply_updates(set(argv[1:]), password)
        except Exception as error:      # whatever it was, the screen is told and stops waiting
            log("RESULT failed %s" % str(error)[:120])
            return 2
    if len(argv) >= 1 and argv[0] == "heal":
        if os.environ.get("GROUND0_DETACHED") != "1" and nothing_to_heal():
            return 0            # the usual case: nothing more is started
        if hand_over(argv):
            return 0
        return heal()
    print(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
