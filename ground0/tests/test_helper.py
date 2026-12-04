#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 Irak4t0n
# SPDX-License-Identifier: MIT
"""Tests for ground0-helper.py's index: it reads the Store's files, which can
change shape with any Store update, and must never fail on them."""
import importlib.util
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(HERE, "..", "..", "projects", "APPLaunch", "APPLaunch", "share", "ground0", "ground0-helper.py")
work = tempfile.mkdtemp(prefix="g0-helper-")
apps, cache, store = (os.path.join(work, d) for d in ("apps", "cache", "store"))
for d in (apps, cache, store):
    os.makedirs(d)
os.environ.update(GROUND0_APPS_DIR=apps, GROUND0_CACHE_DIR=cache, GROUND0_STORE_STATE=store)
spec = importlib.util.spec_from_file_location("ground0_helper", HELPER)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

checks = fails = 0


def check(what, got, wanted):
    global checks, fails
    checks += 1
    if got != wanted:
        fails += 1
        print("FAIL %s: got %r, wanted %r" % (what, got, wanted))


def desktop(name, **fields):
    path = os.path.join(apps, name + ".desktop")
    with open(path, "w") as out:
        out.write("[Desktop Entry]\n" + "".join("%s=%s\n" % kv for kv in fields.items()))
    return path


def registry(data):
    with open(os.path.join(cache, "registry.json"), "w") as out:
        out.write(data if isinstance(data, str) else json.dumps(data))


def installed(data):
    with open(os.path.join(store, "installed.json"), "w") as out:
        out.write(data if isinstance(data, str) else json.dumps(data))


def index():
    helper.build_index()
    rows = {}
    for line in open(os.path.join(cache, "index.tsv")).read().splitlines():
        f = line.split("\t")
        rows[f[5]] = {"exec": f[0], "category": f[1], "uuid": f[2], "have": f[3], "new": f[4]}
    return rows


alpha = desktop("alpha", Name="Alpha", Exec="/usr/bin/alpha", Categories="Game;")
beta = desktop("beta", Name="Beta", Exec="/usr/bin/beta --x")
desktop("noexec", Name="NoExec")
desktop("tabbed", Name="Tab\tbed", Exec="/usr/bin/tabbed")

# Versions
check("1.0 equals 1.0.0", helper.vtuple("1.0") == helper.vtuple("1.0.0"), True)
check("1.10 newer than 1.9", helper.vtuple("1.10") > helper.vtuple("1.9"), True)
check("rev2 newer than rev1", helper.vtuple("0.6.24-rev2") > helper.vtuple("0.6.24-rev1"), True)
check("odd version text", helper.vtuple("banana"), ())

# The normal shape
registry({"apps": [
    {"uuid": "u-alpha", "version": "1.2.0", "categories": ["Games"], "download": {"package": "alpha"}},
    {"uuid": "u-beta", "version": "2.0", "categories": ["Security"], "download": {"package": "beta"}},
]})
installed({"u-alpha": {"files": [alpha], "package": "alpha", "version": "1.1.0"},
           "u-beta": {"files": [beta], "package": "beta", "version": "2.0.0"}})
rows = index()
check("update found", rows["Alpha"]["new"], "1.2.0")
check("category from the store", rows["Alpha"]["category"], "Games")
check("same version in two spellings is not an update", rows["Beta"]["new"], "")
check("entry without Exec is left out", "NoExec" in rows, False)
check("a tab in a name cannot break the columns", rows["Tab bed"]["exec"], "/usr/bin/tabbed")
check("unknown app gets a default category", rows["Tab bed"]["category"], "Other")

# Unchanged content: the file is not rewritten
path = os.path.join(cache, "index.tsv")
os.utime(path, (1000, 1000))
helper.build_index()
check("not rewritten when unchanged", int(os.path.getmtime(path)), 1000)

# Store files in shapes they do not have today
for label, data in [
    ("registry is a list", [{"uuid": "u-alpha", "version": "9", "categories": "Games", "download": None}]),
    ("registry entries are not records", {"apps": ["alpha", 7, None, {"uuid": 5, "categories": [None]}]}),
    ("registry apps is a record", {"apps": {"alpha": {}}}),
    ("registry is a number", 12),
    ("registry is not JSON", "{ not json"),
]:
    registry(data)
    try:
        rows = index()
        check(label, sorted(rows), ["Alpha", "Beta", "Tab bed"])
    except Exception as error:
        check(label, "raised %r" % error, "no error")
registry([{"uuid": "u-alpha", "version": "9", "categories": "Games", "download": None}])
check("a category given as text", index()["Alpha"]["category"], "Games")

registry({"apps": []})
for label, data in [
    ("installed is a list", [1, 2]),
    ("installed files is text", {"u-alpha": {"files": alpha, "package": 5, "version": None}}),
    ("installed entry is text", {"u-alpha": "gone"}),
    ("installed is not JSON", "nope"),
]:
    installed(data)
    try:
        rows = index()
        check(label, rows["Alpha"]["category"], "Games")    # from the .desktop Categories
    except Exception as error:
        check(label, "raised %r" % error, "no error")

# No Store at all
os.remove(os.path.join(store, "installed.json"))
os.remove(os.path.join(cache, "registry.json"))
helper.REGISTRY_URL = "file:///nonexistent/registry.json"
check("no Store files", sorted(index()), ["Alpha", "Beta", "Tab bed"])


# --- an install that was cut short -------------------------------------------
listing = "ii \tgood\niF \thalf-configured\niU \tunpacked\nrc \tremoved\nii \talso-good\n\n"
check("half-configured and unpacked packages are found", helper.cut_short(listing), ["half-configured", "unpacked"])
check("a clean system has nothing to finish", helper.cut_short("ii \ta\nii \tb\n"), [])
check("odd dpkg output is ignored", helper.cut_short("banana\n\t\n"), [])

# Already handed over, or nothing to hand over to: the work runs here.
os.environ["GROUND0_DETACHED"] = "1"
check("no second hand-over once detached", helper.hand_over(["heal"]), False)
del os.environ["GROUND0_DETACHED"]
saved_runtime = os.environ.pop("XDG_RUNTIME_DIR", None)
check("no hand-over without a user session", helper.hand_over(["heal"]), False)
if saved_runtime is not None:
    os.environ["XDG_RUNTIME_DIR"] = saved_runtime

# heal(): quiet when all is well, leaves a fresh Store record and a live install alone.
calls = []
helper.cut_short = lambda listing=None: []
helper.package_work_running = lambda: False
helper.store_work_running = lambda: False
helper.finish_packages = lambda note=None: calls.append("finish") or True
for name in ("heal.stamp", "heal.log"):
    if os.path.exists(os.path.join(cache, name)):
        os.remove(os.path.join(cache, name))
check("heal with nothing wrong", helper.heal(), 0)
check("heal with nothing wrong touches nothing", (calls, os.path.exists(helper.HEAL_STAMP)), ([], False))
pending = os.path.join(store, "pending-package.json")
open(pending, "w").write("{}")
helper.heal()
check("a Store record seconds old is left alone", calls, [])
os.utime(pending, (time.time() - 600, time.time() - 600))
helper.store_work_running = lambda: True
helper.heal()
check("nothing is touched while the Store is at work", calls, [])
helper.store_work_running = lambda: False
helper.heal()
check("an old Store record is acted on", (calls, os.path.exists(helper.HEAL_STAMP)), (["finish"], True))
helper.heal()
check("not again within two minutes", calls, ["finish"])
os.remove(pending)

# A package that cannot be finished is tried at three starts, then left alone
# until the set of unfinished packages changes.
def aged_heal():
    if os.path.exists(helper.HEAL_STAMP):
        os.utime(helper.HEAL_STAMP, (time.time() - 600, time.time() - 600))
    return helper.heal()


del calls[:]
os.remove(helper.HEAL_STAMP)
helper.cut_short = lambda listing=None: ["stuck"]
helper.finish_packages = lambda note=None: calls.append("finish") and False
for _ in range(5):
    aged_heal()
check("a package that will not finish is tried three times, not at every start", calls, ["finish"] * 3)
helper.cut_short = lambda listing=None: ["other", "stuck"]
aged_heal()
check("a different set of unfinished packages is tried again", calls, ["finish"] * 4)
helper.finish_packages = lambda note=None: calls.append("finish") or True
helper.cut_short = lambda listing=None: ["stuck"]
aged_heal()
check("finishing clears the count", open(helper.HEAL_STAMP).read(), "")
helper.cut_short = lambda listing=None: []
os.remove(helper.HEAL_STAMP)

# --- one update at a time, and the screen is told something at once -----------
first = helper.update_lock()
check("the first update gets the lock", first is not None, True)
check("a second update does not", helper.update_lock(), None)
open(helper.LOG, "w").close()
check("a second update steps aside", helper.apply_updates({"u-any"}), 0)
check("and says why without wiping the log", open(helper.LOG).read(), "STATUS an update is already running\n")
check("also when asked from the launcher", helper.main(["apply", "u-any"]), 0)
first.close()
os.environ["GROUND0_DETACHED"] = "1"       # as inside the unit: no hand-over, no 0Hero here
check("without 0Hero the update says so", helper.main(["apply", "u-any"]), 4)
lines = open(helper.LOG).read().splitlines()
check("the log starts with a line at once and ends with a result",
      (lines[0], lines[-1]), ("STATUS getting ready", "RESULT failed 0Hero is not installed"))
del os.environ["GROUND0_DETACHED"]
check("the lock is free again afterwards", helper.update_lock() is not None, True)

# --- choosing what to update: a "-revN" bump counts ---------------------------
class FakeUpdate:
    def __init__(self, uuid, title, package, have, new):
        self.uuid, self.title, self.package, self.have, self.new = uuid, title, package, have, new


class FakeHero:
    SELF_PACKAGE = "zerohero"
    Update = FakeUpdate

    @staticmethod
    def installed_apps():
        return {"u-kvx": ("kvx", "0.1.0-rev10"), "u-same": ("same", "2.0"), "u-hero": ("zerohero", "1.0.0"),
                "u-old": ("old", "1.0"), "local-id": ("bypkg", "1.0")}

    @staticmethod
    def registry_apps():
        return [{"uuid": "u-kvx", "title": "KVX", "version": "0.1.0-rev11", "download": {"package": "kvx"}},
                {"uuid": "u-same", "title": "Same", "version": "2.0.0", "download": {"package": "same"}},
                {"uuid": "u-hero", "title": "0Hero", "version": "1.0.1", "download": {"package": "zerohero"}},
                {"uuid": "u-old", "title": "Old", "version": "1.1", "download": {"package": "old"}},
                {"uuid": "u-bypkg", "title": "By package", "version": "1.2", "download": {"package": "bypkg"}},
                {"title": "No uuid", "version": "9", "download": {"package": "nouuid"}}]


picked = helper.wanted_updates(FakeHero, {"u-kvx", "u-same", "u-hero", "u-bypkg"})
check("a -rev bump is an update, an equal version is not, 0Hero goes last",
      [u.uuid for u in picked], ["u-bypkg", "u-kvx", "u-hero"])
check("versions carried through", [(u.have, u.new) for u in picked if u.uuid == "u-kvx"], [("0.1.0-rev10", "0.1.0-rev11")])
check("only what was asked for", [u.uuid for u in helper.wanted_updates(FakeHero, {"u-old"})], ["u-old"])
check("nothing asked, nothing chosen", helper.wanted_updates(FakeHero, set()), [])


# The Store can be reading a server whose ids differ from the catalog this helper
# built its list from: the app is then recognised by its package name.
class OtherServerHero(FakeHero):
    @staticmethod
    def installed_apps():
        return {"store-id": ("pkgx", "1.0"), "store-y": ("pkgy", "1.0")}

    @staticmethod
    def registry_apps():
        return [{"uuid": "server-id", "title": "X", "version": "2.0", "download": {"package": "pkgx"}},
                {"uuid": "server-y", "title": "Y", "version": "2.0", "download": {"package": "pkgy"}}]


registry({"apps": [{"uuid": "our-id", "version": "2.0", "download": {"package": "pkgx"}},
                   {"uuid": "our-y", "version": "2.0", "download": {"package": "pkgy"}}]})
check("an app is found by package when the ids differ, and only the one asked for",
      [u.uuid for u in helper.wanted_updates(OtherServerHero, {"our-id"})], ["server-id"])

# --- what is installed is what dpkg says, not what the Store last wrote down ----
check("later by dpkg's rules", helper.newer("0.1.0-rev11", "0.1.0-rev10"), True)
check("earlier", helper.newer("0.1.0-rev10", "0.1.0-rev11"), False)
check("tilde and dot spellings of one version", helper.newer("0.0.2~dev0", "0.0.2.dev0"), False)
check("tilde version against an older one", helper.newer("0.0.2~dev0", "0.0.1.dev0"), True)
check("nothing known is not an update", (helper.newer("1.0", ""), helper.newer("", "1.0")), (False, False))
check("package name from the record", helper.record_package({"package": "alpha"}), "alpha")
check("package name from the download's file name",
      helper.record_package({"deb_path": "/x/abcdef0123456789-doom-zero-dev0_0.0.2.dev0_arm64.deb"}), "doom-zero-dev0")
check("no package name", helper.record_package({}), "")

alpha = desktop("alpha", Name="Alpha", Exec="/usr/bin/alpha")
beta = desktop("beta", Name="Beta", Exec="/usr/bin/beta")
registry({"apps": [{"uuid": "u-alpha", "version": "1.2.0", "download": {"package": "alpha"}},
                   {"uuid": "u-beta", "version": "3.0", "download": {"package": "beta"}}]})
# The Store still says 1.1.0 for alpha, but the update did install: dpkg has 1.2.0.
installed({"u-alpha": {"files": [alpha], "package": "alpha", "version": "1.1.0"},
           "u-beta": {"files": [beta], "deb_path": "/x/aaaaaaaaaaaa0000-beta_2.0_all.deb", "version": "2.0"}})
real_dpkg = helper.dpkg_versions
helper.dpkg_versions = lambda packages: {"alpha": "1.2.0"}
rows = index()
check("an update dpkg already has is not offered again", (rows["Alpha"]["have"], rows["Alpha"]["new"]), ("1.2.0", ""))
check("an app dpkg does not know falls back to the Store's record", (rows["Beta"]["have"], rows["Beta"]["new"]), ("2.0", "3.0"))
helper.dpkg_versions = lambda packages: {}
check("without dpkg the Store's record decides", index()["Alpha"]["new"], "1.2.0")
helper.dpkg_versions = real_dpkg

# --- a whole update, with a stand-in for 0Hero's engine ------------------------
hero_dir = os.path.join(work, "zerohero")
os.makedirs(hero_dir)
with open(os.path.join(hero_dir, "zerohero_core.py"), "w") as out:
    out.write('''
SELF_PACKAGE = "zerohero"
class Update:
    def __init__(self, uuid, title, package, have, new):
        self.uuid, self.title, self.package, self.have, self.new = uuid, title, package, have, new
        self.status, self.error = "", ""
def store_busy(): return False
def repair_pending(): return True
def can_sudo(): return True
def installed_apps(): return {"u-good": ("good", "1.0"), "u-fake": ("fake", "1.0"), "u-bad": ("bad", "1.0")}
def registry_apps():
    return [{"uuid": "u-good", "title": "Good", "version": "2.0", "download": {"package": "good"}},
            {"uuid": "u-fake", "title": "Fake", "version": "2.0", "download": {"package": "fake"}},
            {"uuid": "u-bad", "title": "Bad", "version": "2.0", "download": {"package": "bad"}}]
def run_updates(ups, on_change):
    failed = []
    for u in ups:
        u.status = "working"; on_change(u)
        u.status, u.error = ("failed", "no space") if u.package == "bad" else ("done", "")
        on_change(u)
        if u.error: failed.append(u)
    return failed
''')
helper.ZEROHERO_DIR = hero_dir
helper.package_work_running = lambda: False
helper.cut_short = lambda listing=None: []
real_finish = helper.finish_packages
helper.finish_packages = lambda note=None: True
os.environ["GROUND0_DETACHED"] = "1"
helper.dpkg_versions = lambda packages: {"good": "2.0", "fake": "1.0", "bad": "1.0"}   # "fake" did not really install
check("an update with one real success, one false success and one failure", helper.apply_updates({"u-good", "u-fake", "u-bad"}), 1)
lines = open(helper.LOG).read().splitlines()
check("the false success is reported as a failure",
      [l for l in lines if l.startswith("STATUS") and "Fake" in l][-1], "STATUS 2/3 Fake FAILED: reported done, but version 1.0 is still installed")
check("the result names both", lines[-1], "RESULT failed 2 of 3 failed: Bad, Fake")
helper.dpkg_versions = lambda packages: {"good": "2.0"}
check("a clean update reports ok", (helper.apply_updates({"u-good"}), open(helper.LOG).read().splitlines()[-1]), (0, "RESULT ok 1 updated"))
del os.environ["GROUND0_DETACHED"]
helper.dpkg_versions = real_dpkg
helper.finish_packages = real_finish

# --- a launcher entry is read the way the launcher reads it --------------------
odd = os.path.join(apps, "odd.desktop")
with open(odd, "w") as out:
    out.write("[Desktop Action other]\nExec=/bin/wrong\nName=Wrong\n"
              "[Desktop Entry]\r\n# note\nName = Odd One \r\nExec\t=  /usr/bin/odd --go  \nExec=/usr/bin/odd --last\n"
              "[Another Group]\nExec=/bin/also-wrong\n")
check("only [Desktop Entry] counts, blanks around = are ignored, the last of a repeated key wins",
      helper.desktop_fields(odd), {"Name": "Odd One", "Exec": "/usr/bin/odd --last"})
check("and such an entry is in the index under the launcher's Exec", index()["Odd One"]["exec"], "/usr/bin/odd --last")
os.remove(odd)

if fails:
    print("helper: %d of %d checks FAILED" % (fails, checks))
    sys.exit(1)
print("helper: %d checks passed" % checks)
