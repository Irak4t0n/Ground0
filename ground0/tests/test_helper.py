#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 Irak4t0n
# SPDX-License-Identifier: MIT
"""Tests for ground0-helper.py's index: it reads the Store's files, which can
change shape with any Store update, and must never fail on them."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(HERE, "..", "..", "projects", "APPLaunch", "APPLaunch", "share", "ground0", "ground0-helper.py")
work = tempfile.mkdtemp(prefix="g0-helper-")
apps, cache, store = (os.path.join(work, d) for d in ("apps", "cache", "store"))
store_cache = os.path.join(work, "xdg", "cardputerzero-appstore")
for d in (apps, cache, store, store_cache):
    os.makedirs(d)
os.environ.update(GROUND0_APPS_DIR=apps, GROUND0_CACHE_DIR=cache, GROUND0_STORE_STATE=store,
                  XDG_CACHE_HOME=os.path.join(work, "xdg"), GROUND0_STORE_BIN=os.path.join(work, "store-program"))
spec = importlib.util.spec_from_file_location("ground0_helper", HELPER)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

real_package_work = helper.package_work_running
true_finish = helper.finish_packages
helper.store_work_running = lambda: False     # whatever else runs on this machine is not the Store
real_owners_function = helper.dpkg_owners
helper.dpkg_owners = lambda paths: {}         # and its dpkg knows nothing of these made-up entries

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


def store_catalog(apps, age=0):
    """What the Store has cached as its catalog (None: nothing), refreshed `age` seconds ago."""
    path = os.path.join(store_cache, "registry-default.json")
    if apps is None:
        if os.path.exists(path):
            os.remove(path)
        return
    with open(path, "w") as out:
        json.dump({"full": {"apps": apps}}, out)
    os.utime(path, (time.time() - age,) * 2)


def store_program(apps):
    """The Store's own program: asked to refresh, it fetches `apps` (None: it fails)."""
    program = os.environ["GROUND0_STORE_BIN"]
    server = os.path.join(work, "server.json")
    with open(server, "w") as out:
        json.dump({"full": {"apps": apps}}, out)
    with open(program, "w") as out:
        out.write("#!/bin/sh\necho x >> %s\n" % os.path.join(work, "refreshes"))
        out.write("exit 1\n" if apps is None else "cp %s %s\n" % (server, os.path.join(store_cache, "registry-default.json")))
    os.chmod(program, 0o755)


def refreshes():
    try:
        return len(open(os.path.join(work, "refreshes")).read().split())
    except OSError:
        return 0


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

real_cut_short = helper.cut_short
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
helper.HEAL_WAIT, helper.HEAL_PAUSE = 0.3, 0.05
helper.heal()
check("nothing is touched while the Store is at work", calls, [])
# The Store's work ends while the repair waits: the repair then goes ahead. (It used
# to give up at once, and nothing looked again until the home screen next started.)
polls = []
helper.store_work_running = lambda: polls.append(1) or len(polls) < 4
helper.HEAL_WAIT = 30
helper.heal()
check("the repair waits for the Store's work to end and then acts", (calls, len(polls) >= 4), (["finish"], True))
check("and says in its log why it came late", "another install has ended" in open(helper.HEAL_LOG).read(), True)
del calls[:]
os.remove(helper.HEAL_STAMP)
# Two repairs do not both wait: the second finds the first one waiting and leaves.
waiting = open(os.path.join(cache, "heal.lock"), "w")
helper.fcntl.flock(waiting, helper.fcntl.LOCK_EX)
helper.store_work_running = lambda: True
began = time.time()
helper.heal()
check("a second repair does not queue up behind a waiting one", (calls, time.time() - began < 5), ([], True))
waiting.close()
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
    def registry_apps():
        return [{"uuid": "u-kvx", "title": "KVX", "version": "0.1.0-rev11", "download": {"package": "kvx"}},
                {"uuid": "u-same", "title": "Same", "version": "2.0.0", "download": {"package": "same"}},
                {"uuid": "u-hero", "title": "0Hero", "version": "1.0.1", "download": {"package": "zerohero"}},
                {"uuid": "u-old", "title": "Old", "version": "1.1", "download": {"package": "old"}},
                {"uuid": "u-bypkg", "title": "By package", "version": "1.2", "download": {"package": "bypkg"}},
                {"title": "No uuid", "version": "9", "download": {"package": "nouuid"}}]


def have(**records):
    """Store records, one launcher entry each: store_id=(package, version)."""
    installed({uuid.replace("_", "-"): {"files": [desktop(package, Name=package, Exec="/usr/bin/" + package)],
                                        "package": package, "version": version}
               for uuid, (package, version) in records.items()})


have(u_kvx=("kvx", "0.1.0-rev10"), u_same=("same", "2.0"), u_hero=("zerohero", "1.0.0"),
     u_old=("old", "1.0"), local_id=("bypkg", "1.0"))
real_versions = helper.dpkg_versions
helper.dpkg_versions = lambda packages: {}      # the records decide here; dpkg has its own tests below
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
    def registry_apps():
        return [{"uuid": "server-id", "title": "X", "version": "2.0", "download": {"package": "pkgx"}},
                {"uuid": "server-y", "title": "Y", "version": "2.0", "download": {"package": "pkgy"}}]


registry({"apps": [{"uuid": "our-id", "version": "2.0", "download": {"package": "pkgx"}},
                   {"uuid": "our-y", "version": "2.0", "download": {"package": "pkgy"}}]})
have(store_id=("pkgx", "1.0"), store_y=("pkgy", "1.0"))
check("an app is found by package when the ids differ, and only the one asked for",
      [u.uuid for u in helper.wanted_updates(OtherServerHero, {"our-id"})], ["server-id"])
helper.dpkg_versions = real_versions
for name in ("kvx", "same", "zerohero", "old", "bypkg", "pkgx", "pkgy"):
    os.remove(os.path.join(apps, name + ".desktop"))
installed({})

# --- what is installed is what dpkg says, not what the Store last wrote down ----
check("later by dpkg's rules", helper.newer("0.1.0-rev11", "0.1.0-rev10"), True)
check("earlier", helper.newer("0.1.0-rev10", "0.1.0-rev11"), False)
check("tilde and dot spellings of one version", helper.newer("0.0.2~dev0", "0.0.2.dev0"), False)
check("tilde version against an older one", helper.newer("0.0.2~dev0", "0.0.1.dev0"), True)
check("nothing known is not an update", (helper.newer("1.0", ""), helper.newer("", "1.0")), (False, False))
# dpkg's rules are applied by the helper itself: starting dpkg for every app with
# an update made the list slow to build on the device.
for new_version, have_version, wanted in (
        ("1.0-2", "1.0-1", True), ("1.0-1", "1.0-2", False), ("1.10", "1.9", True), ("1.0-rev10", "1.0-rev9", True),
        ("1:0.1", "9.9", True), ("9.9", "1:0.1", False), ("2:1.0", "1:9.0", True),
        ("1.0~rc1", "1.0", False), ("1.0", "1.0~rc1", True), ("1.0~~", "1.0~", False), ("1.0+b1", "1.0", True),
        ("1.0a", "1.0", True), ("1.0", "1.0a", False), ("1.0-1+b2", "1.0-1", True), ("1.0-1~bpo1", "1.0-1", False),
        ("1.19.0.cardputer.zero.10", "1.19.0.cardputer.zero.7", True), ("0.1.2-m5stack2", "0.1.2-m5stack1", True),
        ("1.0-1-2", "1.0-1-1", True), ("1.A", "1.a", False), ("1.a", "1.A", True)):
    check("dpkg's order: %s against %s" % (new_version, have_version), helper.newer(new_version, have_version), wanted)
# Only a version written two ways counts as "the same". The rule used to be wider
# (the first number in each part), and hid real updates such as these.
check("a bump inside a word is an update", (helper.newer("0.1.2-m5stack2", "0.1.2-m5stack1"), helper.newer("1.0b", "1.0a"), helper.newer("1.0.1", "1.0-1")),
      (True, True, True))
check("an epoch is not a spelling", helper.newer("1:0.1-2", "1.0.1-2"), True)
check("two spellings of one version are not an update, either way",
      [helper.newer(a, b) for a, b in (("2.0.0", "2.0"), ("2.0", "2.0.0"), ("0.0.2~dev0", "0.0.2.dev0"), ("0.0.2.dev0", "0.0.2~dev0"))], [False] * 4)
check("text that is no version at all goes by its numbers", (helper.newer("banana", "1.0"), helper.newer("v2", "v1"), helper.newer("1.0", "banana")),
      (False, True, True))
versions = ["1.0", "1.0-1", "1.0-0", "1:0.1-2", "0.0.3~dev0", "0.0.3.dev0", "0.0.3", "0.0.3+b1", "0.1.0-rev10", "0.1.0-rev9",
            "1.0~rc1-1", "1.0-1~bpo1", "007", "7.1", "1.a", "1.+", "1.0-1-2", "0.5.0-rev3"]
try:
    asked = [(a, b, subprocess.run(["dpkg", "--compare-versions", a, "gt", b], capture_output=True))
             for a in versions for b in versions if helper._spelling(a) != helper._spelling(b)]
except OSError:
    asked = []                                  # no dpkg on this machine: the table above stands alone
check("and it agrees with dpkg on every pair (%d asked)" % len(asked),
      [(a, b) for a, b, r in asked if helper.newer(a, b) != (r.returncode == 0)], [])
real_run = helper.subprocess.run
helper.subprocess.run = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a program was started"))
helper.newer.cache_clear()
check("no program is started to compare versions", helper.newer("2.0-1", "1.0-1"), True)
helper.subprocess.run = real_run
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
def registry_apps():
    return [{"uuid": "u-good", "title": "Good", "version": "2.0", "download": {"package": "good"}},
            {"uuid": "u-fake", "title": "Fake", "version": "2.0", "download": {"package": "fake"}},
            {"uuid": "u-bad", "title": "Bad", "version": "2.0", "download": {"package": "bad"}}]
INSTALLED = {"good": "1.0", "fake": "1.0", "bad": "1.0"}      # what dpkg has
def run_updates(ups, on_change):
    failed = []
    for u in ups:
        u.status = "working"; on_change(u)
        u.status, u.error = ("failed", "no space") if u.package == "bad" else ("done", "")
        if u.package == "good": INSTALLED["good"] = u.new       # "fake" says done and installs nothing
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
have(u_good=("good", "1.0"), u_fake=("fake", "1.0"), u_bad=("bad", "1.0"))
sys.path.insert(0, hero_dir)
import zerohero_core as stand_in
helper.dpkg_versions = lambda packages: dict(stand_in.INSTALLED)
check("an update with one real success, one false success and one failure", helper.apply_updates({"u-good", "u-fake", "u-bad"}), 1)
lines = open(helper.LOG).read().splitlines()
check("the false success is reported as a failure",
      [l for l in lines if l.startswith("STATUS") and "Fake" in l][-1], "STATUS 2/3 Fake FAILED: reported done, but version 1.0 is still installed")
check("the result names both", lines[-1], "RESULT failed 2 of 3 failed: Bad, Fake")
stand_in.INSTALLED["good"] = "1.0"
check("a clean update reports ok", (helper.apply_updates({"u-good"}), open(helper.LOG).read().splitlines()[-1]), (0, "RESULT ok 1 updated"))
del os.environ["GROUND0_DETACHED"]
helper.dpkg_versions = real_dpkg
helper.finish_packages = real_finish

# --- an update check is not an install -----------------------------------------
# On a Cardputer Zero an update checker ran `apt-get -s upgrade` for a quarter of an
# hour after a start. That was taken for an install in progress, so an install that
# had been cut short was neither finished nor waited for, and every update failed
# with "the Store has an unfinished transaction" until the next start.
check("a simulated upgrade changes nothing", helper.apt_changes(["apt-get", "-s", "-o", "Debug::NoLocking=1", "upgrade"]), False)
check("nor does one spelled out, or folded into other switches",
      [helper.apt_changes(["apt-get"] + a) for a in (["--simulate", "dist-upgrade"], ["-qsy", "install", "x"], ["--dry-run", "remove", "x"])],
      [False, False, False])
check("a listing, a search and a refresh of the lists install nothing",
      [helper.apt_changes(a) for a in (["apt", "list", "--upgradable"], ["apt", "show", "install"][:2], ["apt-get", "update"], ["apt-get"])],
      [False, False, False, False])
check("an install, an upgrade and a removal do",
      [helper.apt_changes(a) for a in (["apt-get", "-y", "install", "/tmp/x.deb"], ["apt", "full-upgrade"], ["apt-get", "-y", "-o", "Dpkg::Use-Pty=0", "purge", "x"])],
      [True, True, True])
fake_bin = os.path.join(work, "stand-ins")
os.makedirs(fake_bin)
with open(os.path.join(fake_bin, "apt-get"), "w") as out:
    out.write("#!/bin/sh\nsleep 60\n")
os.chmod(os.path.join(fake_bin, "apt-get"), 0o755)


def running_apt(*arguments):
    process = subprocess.Popen([os.path.join(fake_bin, "apt-get")] + list(arguments), stderr=subprocess.DEVNULL)
    for _ in range(100):        # until it shows under that name
        if subprocess.run(["pgrep", "-x", "apt-get"], capture_output=True).returncode == 0:
            break
        time.sleep(0.05)
    return process


def stop(process):
    subprocess.run(["pkill", "-P", str(process.pid)], capture_output=True)      # its sleep
    process.kill()
    process.wait()


helper.package_work_running = real_package_work
check("with no apt or dpkg about, no package work is seen", helper.package_work_running(), False)
simulation = running_apt("-s", "-o", "Debug::NoLocking=1", "upgrade")
check("a running update check is not package work", helper.package_work_running(), False)

# The whole night in one go: a package was cut short, the checker is running, and
# an update is asked for. It finishes the package and updates.
state = {"cut": True, "finished": 0}
helper.cut_short = lambda listing=None: ["flintpkg"] if state["cut"] else []
helper.finish_packages = lambda note=None: state.update(cut=False, finished=state["finished"] + 1) or True
stand_in.store_busy = lambda: state["cut"]
stand_in.repair_pending = lambda: not state["cut"]
stand_in.INSTALLED["good"] = "1.0"
helper.dpkg_versions = lambda packages: dict(stand_in.INSTALLED)
os.environ["GROUND0_DETACHED"] = "1"
helper.WAIT_PAUSE = 0.05
result = helper.apply_updates({"u-good"})
lines = open(helper.LOG).read().splitlines()
check("an update asked for while the checker runs finishes the cut-short package and goes ahead",
      (result, state["finished"], lines[-1]), (0, 1, "RESULT ok 1 updated"))
check("and says on the screen what it is finishing", "STATUS Finishing flintpkg first - don't switch off" in lines, True)
stop(simulation)
real_install = running_apt("-y", "install", "/tmp/other.deb")
check("a real install by somebody else is package work", helper.package_work_running(), True)
stop(real_install)

# Somebody else is finishing it (the home screen's own repair): the update waits for
# that, says what for, and then runs.
import threading
state.update(cut=True, finished=0)
stand_in.INSTALLED["good"] = "1.0"
other = helper.repair_open(["Flint"])
check("the repair says what it is finishing", (other is not None, helper.repair_running()), (True, "Flint"))
check("a second repair cannot start beside it", helper.repair_open(["Flint"]), None)


def repair_ends():
    time.sleep(0.6)
    state["cut"] = False
    helper.repair_close(other)


threading.Thread(target=repair_ends).start()
began = time.time()
result = helper.apply_updates({"u-good"})
lines = open(helper.LOG).read().splitlines()
check("an update started during a repair waits for it and then runs",
      (result, state["finished"], time.time() - began > 0.5, lines[-1]), (0, 0, True, "RESULT ok 1 updated"))
check("and says what it is waiting for", "STATUS Finishing Flint first - don't switch off" in lines, True)
check("nothing is left marked as being finished", helper.repair_running(), "")
# The marker of a repair that a power cut ended is a file nobody holds: it says nothing.
with open(helper.REPAIR, "w") as out:
    out.write("Flint\n")
check("a marker left behind by a power cut is not a repair", (helper.repair_running(), helper.being_finished()), ("", ""))
# A repair that outlasts the wait: the update says so, in words that say what to do.
state.update(cut=True, finished=0)
other = helper.repair_open(["Flint"])
helper.WAIT_LIMIT = 0.3
result = helper.apply_updates({"u-good"})
check("a repair that outlasts the wait is named, with what to do",
      (result, open(helper.LOG).read().splitlines()[-1]), (3, "RESULT failed Flint is still installing; try again in a few minutes"))
helper.repair_close(other)
helper.WAIT_LIMIT = 3600
# A package whose install script fails every time: said as that, by name.
helper.finish_packages = lambda note=None: False
result = helper.apply_updates({"u-good"})
check("a package that cannot be finished is named",
      (result, open(helper.LOG).read().splitlines()[-1]), (3, "RESULT failed the install of flintpkg could not be finished"))
state["cut"] = False

# --- the real finishing step, with a stand-in for sudo --------------------------
with open(os.path.join(fake_bin, "sudo"), "w") as out:
    out.write("#!/bin/sh\necho \"$@\" >> %s\nsleep 0.8\n: > %s\n" % (os.path.join(work, "sudo-calls"), os.path.join(work, "configured")))
os.chmod(os.path.join(fake_bin, "sudo"), 0o755)
saved_path = os.environ["PATH"]
os.environ["PATH"] = fake_bin + os.pathsep + saved_path
registry({"apps": [{"uuid": "u-flint", "title": "Flint  Dashboard", "version": "2", "download": {"package": "flintpkg"}}]})
helper.cut_short = lambda listing=None: [] if os.path.exists(os.path.join(work, "configured")) else ["flintpkg", "unknownpkg"]
helper.finish_packages = true_finish
seen = []
watcher = threading.Thread(target=lambda: [seen.append(helper.repair_running()) or time.sleep(0.1) for _ in range(6)])
watcher.start()
notes = []
check("finishing reports success once dpkg has configured them", helper.finish_packages(notes.append), True)
watcher.join()
check("while it runs, the screen can read which apps, by the names the user knows", "Flint Dashboard, unknownpkg" in seen, True)
check("and nothing once it has ended", helper.repair_running(), "")
check("dpkg was asked to configure exactly those", open(os.path.join(work, "sudo-calls")).read().split()[-4:],
      ["dpkg", "--configure", "flintpkg", "unknownpkg"])
check("a package that had to be finished is remembered as a slow one",
      (helper.slowness("flintpkg") >= helper.SLOW, helper.slowness("unknownpkg") >= helper.SLOW), (True, True))
os.environ["PATH"] = saved_path
os.remove(os.path.join(work, "configured"))
os.remove(helper.TIMES)

# --- slow installs go last -------------------------------------------------------
check("an ordinary package is not slow, one known to be is", (helper.slowness("good", {}), helper.slowness("flint", {})), (0, 360))
check("what this device measured counts for more than what is known from elsewhere",
      (helper.slowness("flint", {"flint": 40}), helper.slowness("good", {"good": 400})), (0, 400))
helper.remember_time("good", 12.7)
helper.remember_time("bad", 500)
helper.remember_time("bad", 200, at_least=True)
check("an install that failed says how long it takes at least, and does not shorten a longer time on record",
      helper.install_times(), {"good": 12, "bad": 500})
helper.remember_time("bad", 200)
check("a completed one replaces the time", helper.install_times()["bad"], 200)
with open(helper.TIMES, "w") as out:
    out.write('{"good": "soon", "bad": -4, "fake": 300, "odd": [1]}')
check("a damaged record of times is read for what it holds", helper.install_times(), {"fake": 300})
with open(helper.TIMES, "w") as out:
    out.write("not json")
check("or for nothing", (helper.install_times(), helper.slowness("fake")), ({}, 0))
os.remove(helper.TIMES)
check("names too long for one line are shortened", (helper.brief(["Flint"]), helper.brief(["Flint Dashboard", "Other App", "Third"])),
      ("Flint", "Flint Dashboard +2"))

have(u_good=("good", "1.0"), u_fake=("fake", "1.0"), u_bad=("bad", "1.0"))
helper.remember_time("bad", 400)
stand_in.INSTALLED.update(good="1.0", fake="1.0", bad="1.0")
stand_in.store_busy = lambda: False
stand_in.repair_pending = lambda: True
helper.finish_packages = lambda note=None: True
helper.cut_short = lambda listing=None: []
check("a package that took minutes last time is put after the quick ones",
      [u.title for u in helper.wanted_updates(stand_in, {"u-good", "u-fake", "u-bad"})], ["Fake", "Good", "Bad"])
os.remove(helper.TIMES)
check("with nothing on record the order is by name", [u.title for u in helper.wanted_updates(stand_in, {"u-good", "u-fake", "u-bad"})],
      ["Bad", "Fake", "Good"])
helper.remember_time("fake", 400)
helper.remember_time("bad", 100)
helper.apply_updates({"u-good", "u-fake", "u-bad"})
lines = open(helper.LOG).read().splitlines()
check("the screen says that the slow one takes a while", [l for l in lines if "3/3 Fake 1.0" in l], ["STATUS 3/3 Fake 1.0 -> 2.0 (~7 min)"])
times = helper.install_times()
check("each install is timed; one that failed at once keeps the longer time on record",
      (sorted(times), times["good"] < 5, times["fake"] < 5, times["bad"]), (["bad", "fake", "good"], True, True, 100))
# An install script that ran out of time leaves the package half set up: it is finished
# at the end of the batch, not at the next start.
state.update(cut=True, finished=0)
helper.cut_short = lambda listing=None: ["bad"] if state["cut"] and state.get("after") else []
helper.finish_packages = lambda note=None: state.update(cut=False, finished=state["finished"] + 1) or True
real_run = stand_in.run_updates


def run_and_cut(ups, on_change):
    failed = real_run(ups, on_change)
    state["after"] = True
    return failed


stand_in.run_updates = run_and_cut
stand_in.INSTALLED.update(good="1.0", fake="1.0", bad="1.0")
helper.apply_updates({"u-good", "u-bad"})
lines = open(helper.LOG).read().splitlines()
check("a package a failed install left half set up is finished at the end of the batch",
      (state["finished"], "STATUS Finishing bad - don't switch off" in lines, lines[-1]), (1, True, "RESULT failed 1 of 2 failed: Bad"))
stand_in.run_updates = real_run
state.pop("after")
del os.environ["GROUND0_DETACHED"]
helper.dpkg_versions = real_dpkg
helper.finish_packages = real_finish
helper.cut_short = lambda listing=None: []
helper.package_work_running = lambda: False
os.remove(helper.TIMES)

# --- the list and the updater decide from the same facts -----------------------
# An app stayed in the Updates list for good when the list offered an update that
# the updater then found nothing to do about. Both now read the Store's records
# and dpkg the same way, and both go by the Store's own catalog.
def catalog(alpha_version):
    return [{"uuid": "u-alpha", "title": "Alpha", "version": alpha_version, "categories": ["Games"],
             "download": {"package": "alpha"}}]


def no_refresh_yet():
    for name in (helper.CATALOG_LOCK, os.path.join(work, "refreshes")):
        if os.path.exists(name):
            os.remove(name)


check("a catalog as the public registry has it", len(helper.catalog_apps({"apps": catalog("1")})), 1)
check("as the Store keeps it", len(helper.catalog_apps({"full": {"apps": catalog("1")}, "index": {"apps": []}})), 1)
check("as a bare list", len(helper.catalog_apps(catalog("1") + ["junk", 5])), 1)
check("and anything else is no catalog", [helper.catalog_apps(x) for x in (None, 5, "text", {}, {"apps": "x"}, {"full": 3})], [[]] * 6)
sample = {"full": {"apps": [{"uuid": "u1", "title": "\u8d77\u5366 \U0001f600", "version": "1.2", "categories": ["\u5de5\u5177"],
                             "description": "x" * 500, "i18n": {"ja": {"title": "t"}}, "download": {"package": "p1", "url": "u"}}]}}
for label, raw in (("as UTF-8", json.dumps(sample, ensure_ascii=False).encode("utf-8")), ("with \\u escapes", json.dumps(sample).encode("ascii"))):
    check("a catalog read in little memory, written %s, reads the same" % label, helper.catalog_apps(helper.parse_catalog(raw)),
          [{"uuid": "u1", "title": "\u8d77\u5366 \U0001f600", "version": "1.2", "categories": ["\u5de5\u5177"], "download": {"package": "p1"}}])
check("text that is not UTF-8 is kept as it came", helper.parse_catalog(b'[{"uuid": "u", "title": "caf\xe9"}]')[0]["title"], "caf\xe9")

alpha = desktop("alpha", Name="Alpha", Exec="/usr/bin/alpha")
os.remove(os.path.join(apps, "beta.desktop"))
registry({"apps": catalog("1.2.0")})
store_catalog(None)
store_program(None)
no_refresh_yet()

# The record does not say which package the app is (or says a name dpkg does not
# know) and still has the old version: the package that owns the launcher entry
# is the app's package, and dpkg has its version.
helper.dpkg_versions = lambda packages: {p: v for p, v in {"alpha": "1.2.0"}.items() if p in set(packages)}
helper.dpkg_owners = lambda paths: {p: "alpha" for p in paths if p == os.path.realpath(alpha)}
for what, record in (("no package name", {"files": [alpha], "version": "1.1.0"}),
                     ("an unusable file name", {"files": [alpha], "deb_path": "/x/download.deb", "version": "1.1.0"}),
                     ("a name dpkg does not know", {"files": [alpha], "package": "alpha-old", "version": "1.1.0"})):
    installed({"u-alpha": record})
    check("a record with %s: the owner of the entry is asked" % what,
          (index()["Alpha"]["have"], index()["Alpha"]["new"]), ("1.2.0", ""))
helper.dpkg_versions = lambda packages: {p: v for p, v in {"alpha": "1.1.0"}.items() if p in set(packages)}
installed({"u-alpha": {"files": [alpha], "version": "0.9"}})
check("and an app that really is behind is offered, at dpkg's version", (index()["Alpha"]["have"], index()["Alpha"]["new"]), ("1.1.0", "1.2.0"))


class StoreHero(FakeHero):
    catalog = catalog("1.2.0")

    @classmethod
    def registry_apps(cls):
        return cls.catalog


check("and the updater takes it, record or no record",
      [(u.package, u.have, u.new) for u in helper.wanted_updates(StoreHero, {"u-alpha"})], [("alpha", "1.1.0", "1.2.0")])

# dpkg's answer to "who owns this file", in the forms it comes in
bindir = os.path.join(work, "bin")
os.makedirs(bindir)
with open(os.path.join(bindir, "dpkg-query"), "w") as out:
    out.write("#!/bin/sh\ncat <<'END'\nalpha: /a/alpha.desktop\nbeta:arm64: /a/beta.desktop\n"
              "one, two: /a/shared.desktop\ndiversion by ground0 from: /a/diverted.desktop\nother: /a/not-asked.desktop\nEND\n")
os.chmod(os.path.join(bindir, "dpkg-query"), 0o755)
path_before = os.environ["PATH"]
os.environ["PATH"] = bindir + ":" + path_before
check("who owns a file: one package, with or without its architecture; nothing else",
      real_owners_function(["/a/alpha.desktop", "/a/beta.desktop", "/a/shared.desktop", "/a/diverted.desktop", "/a/gone.desktop"]),
      {"/a/alpha.desktop": "alpha", "/a/beta.desktop": "beta"})
os.environ["PATH"] = path_before

# The Store installs what its own catalog lists. Ground0's copy of the public
# catalog only tells it that there may be something new.
helper.dpkg_owners = lambda paths: {}
installed({"u-alpha": {"files": [alpha], "package": "alpha", "version": "1.1.0"}})
check("an update leaves a note that the Store has just been asked", time.time() - os.path.getmtime(helper.CATALOG_LOCK) < 60, True)
no_refresh_yet()
check("the Store has no catalog yet: the public one decides", index()["Alpha"]["new"], "1.2.0")
store_catalog(catalog("1.1.0"), age=0)
check("the Store's catalog is the newer copy and offers nothing: not offered", (index()["Alpha"]["new"], refreshes()), ("", 0))
check("the app keeps its category all the same", index()["Alpha"]["category"], "Games")
store_catalog(catalog("1.1.0"), age=7200)
store_program(catalog("1.2.0"))
check("the Store's catalog is the older copy: it is asked to refresh, and then offers it", (index()["Alpha"]["new"], refreshes()), ("1.2.0", 1))
no_refresh_yet()
store_catalog(catalog("1.1.0"), age=7200)
store_program(catalog("1.1.0"))
check("its server is behind too: not offered", (index()["Alpha"]["new"], refreshes()), ("", 1))
store_catalog(catalog("1.1.0"), age=7200)
check("and it is not asked again within ten minutes", (index()["Alpha"]["new"], refreshes()), ("", 1))
no_refresh_yet()
store_program(None)
check("its refresh fails: not offered, since it could not be installed", (index()["Alpha"]["new"], refreshes()), ("", 1))
no_refresh_yet()
helper.store_work_running = lambda: True
check("the Store is busy: it is left alone", (index()["Alpha"]["new"], refreshes()), ("", 0))
helper.store_work_running = lambda: False
store_catalog(catalog("1.2.0"), age=7200)
check("both catalogs agree: no refresh is needed", (index()["Alpha"]["new"], refreshes()), ("1.2.0", 0))

# The list offered an update and the updater finds there is nothing to do (the
# Store, once refreshed, does not have it): the list is put right there and then.
store_catalog(None)
check("offered while the Store had no catalog", index()["Alpha"]["new"], "1.2.0")
with open(os.path.join(hero_dir, "zerohero_core.py"), "a") as out:
    out.write("def registry_apps(): return %r\n" % catalog("1.1.0"))
import importlib
importlib.reload(stand_in)
store_catalog(catalog("1.1.0"), age=0)          # what the Store's refresh, inside the update, left behind
os.environ["GROUND0_DETACHED"] = "1"
helper.finish_packages = lambda note=None: True
check("the updater says there is nothing to update", (helper.apply_updates({"u-alpha"}), open(helper.LOG).read().splitlines()[-1]),
      (0, "RESULT ok nothing to update"))
helper.finish_packages = real_finish
del os.environ["GROUND0_DETACHED"]
rows = {f[5]: f[4] for f in (line.split("\t") for line in open(os.path.join(cache, "index.tsv")).read().splitlines())}
check("and the app has left the list without anyone asking for a new one", rows["Alpha"], "")
helper.dpkg_versions = real_dpkg
store_catalog(None)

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

# --- answers kept until the file they came from changes ------------------------
def aged(path, seconds=60):
    """Make a file look as if it was last written `seconds` ago (an answer is only
    kept for a file that has been left alone for a while)."""
    then = time.time() - seconds
    os.utime(path, (then, then))


big = os.path.join(work, "registry-big.json")
entry = {"uuid": "u-big", "title": "Big", "version": "1.0", "categories": ["Games"], "description": "x" * 5000,
         "download": {"package": "big", "url": "https://example.invalid/big.deb", "sha256": "0" * 64}}
with open(big, "w") as out:
    json.dump({"full": {"apps": [entry]}, "index": {"apps": [entry]}}, out)
aged(big)
parses = []
real_catalog_apps = helper.catalog_apps
helper.catalog_apps = lambda data: parses.append(1) or real_catalog_apps(data)
first = helper.read_catalog(big)
check("a catalog is cut down to what is used", first, [{"uuid": "u-big", "title": "Big", "version": "1.0", "categories": ["Games"], "download": {"package": "big"}}])
check("and read again without going through the whole file", (helper.read_catalog(big), len(parses)), (first, 1))
entry["version"] = "2.0"
with open(big, "w") as out:
    json.dump({"full": {"apps": [entry]}, "index": {"apps": [entry]}}, out)
check("a catalog written a moment ago is read in full, the old answer is not used", (helper.read_catalog(big)[0]["version"], len(parses)), ("2.0", 2))
check("and read in full again: nothing is kept for a file that fresh", (helper.read_catalog(big)[0]["version"], len(parses)), ("2.0", 3))
aged(big, 30)
check("once it has been left alone, its answer is kept", (helper.read_catalog(big)[0]["version"], helper.read_catalog(big)[0]["version"], len(parses)), ("2.0", "2.0", 4))
with open(os.path.join(cache, "slim-registry-big.json"), "w") as out:
    out.write("{ not json")
check("a kept answer that cannot be read is ignored", (helper.read_catalog(big)[0]["version"], len(parses)), ("2.0", 5))
kept_file = json.load(open(os.path.join(cache, "slim-registry-big.json")))
kept_file["value"] = "not a list"
json.dump(kept_file, open(os.path.join(cache, "slim-registry-big.json"), "w"))
check("so is one of the wrong shape", (helper.read_catalog(big)[0]["version"], len(parses)), ("2.0", 6))
os.remove(big)
try:
    helper.read_catalog(big)
    gone = "read"
except OSError:
    gone = "error"
check("a catalog that is gone is an error, kept answer or not", gone, "error")
helper.catalog_apps = real_catalog_apps

# dpkg's answers are kept the same way, by the state of dpkg's own records.
dpkg_dir = os.path.join(work, "dpkg")
for d in ("updates", "info"):
    os.makedirs(os.path.join(dpkg_dir, d))
with open(os.path.join(dpkg_dir, "status"), "w") as out:
    out.write("Package: one\nVersion: 1.0\n")
for name in ("status", "updates", "info"):
    aged(os.path.join(dpkg_dir, name))
real_dpkg_dir, helper.DPKG_DIR = helper.DPKG_DIR, dpkg_dir
asked = []
installed_now = {"one": "1.0"}
real_ask_versions, real_ask_owners = helper.ask_dpkg_versions, helper.ask_dpkg_owners
helper.ask_dpkg_versions = lambda packages: asked.append(list(packages)) or {p: installed_now[p] for p in packages if p in installed_now}
helper.ask_dpkg_owners = lambda paths: asked.append(list(paths)) or {p: "one" for p in paths if p == "/one.desktop"}
check("dpkg is asked once", (helper.dpkg_versions(["one", "none"]), asked), ({"one": "1.0"}, [["none", "one"]]))
check("and not again for what it has answered, a package it does not have included",
      (helper.dpkg_versions(["one"]), helper.dpkg_versions(["none"]), asked), ({"one": "1.0"}, {}, [["none", "one"]]))
check("only for what is new", (helper.dpkg_versions(["one", "two"]), asked[1:]), ({"one": "1.0"}, [["two"]]))
check("who owns a file is kept as well", (real_owners_function(["/one.desktop", "/x"]), real_owners_function(["/one.desktop", "/x"]), asked[2:]),
      ({"/one.desktop": "one"}, {"/one.desktop": "one"}, [["/one.desktop", "/x"]]))
helper._dpkg.update(stamp=None, versions={}, owners={})       # as a helper started later would be
check("a later run of the helper reads the kept answers", (helper.dpkg_versions(["one", "none"]), len(asked)), ({"one": "1.0"}, 3))
installed_now["one"] = "2.0"
with open(os.path.join(dpkg_dir, "status"), "w") as out:
    out.write("Package: one\nVersion: 2.0\n")
check("dpkg's records were written a moment ago: it is asked, whatever was kept", (helper.dpkg_versions(["one"]), len(asked)), ({"one": "2.0"}, 4))
check("and asked again: nothing is kept while they are that fresh", (helper.dpkg_versions(["one"]), len(asked)), ({"one": "2.0"}, 5))
aged(os.path.join(dpkg_dir, "status"), 30)
check("left alone, the new answer is kept", (helper.dpkg_versions(["one"]), helper.dpkg_versions(["one"]), len(asked)), ({"one": "2.0"}, {"one": "2.0"}, 6))
aged(os.path.join(dpkg_dir, "updates"), 20)          # an install under way leaves its notes here first
installed_now["one"] = "3.0"
check("a change in dpkg's folder of updates under way counts as a change", (helper.dpkg_versions(["one"]), len(asked)), ({"one": "3.0"}, 7))


def install_meanwhile(packages):
    asked.append(list(packages))
    answer = {p: installed_now[p] for p in packages if p in installed_now}
    if len(asked) == 8:                 # dpkg finishes something just as it is asked
        installed_now["three"] = "9.0"
        aged(os.path.join(dpkg_dir, "status"), 10)
    return answer


helper.ask_dpkg_versions = install_meanwhile
check("dpkg changes while it is being asked: it is asked afresh, and the first answer is not kept",
      (helper.dpkg_versions(["three"]), len(asked), helper.dpkg_versions(["three"]), len(asked)), ({"three": "9.0"}, 9, {"three": "9.0"}, 10))
helper.ask_dpkg_versions = lambda packages: None
check("dpkg cannot be asked: what is known is still given, nothing is made up", (helper.dpkg_versions(["three", "four"]), ), ({"three": "9.0"},))
os.remove(os.path.join(dpkg_dir, "status"))
helper.ask_dpkg_versions = lambda packages: asked.append(list(packages)) or {"one": "3.0"}
check("no records to go by: dpkg is simply asked", (helper.dpkg_versions(["one"]), helper.dpkg_versions(["one"]), len(asked)), ({"one": "3.0"}, {"one": "3.0"}, 12))
helper.ask_dpkg_versions, helper.ask_dpkg_owners, helper.DPKG_DIR = real_ask_versions, real_ask_owners, real_dpkg_dir
helper._dpkg.update(stamp=None, versions={}, owners={})

# The index is the same whether its inputs were read in full or taken from what was kept.
for stale in os.listdir(apps):
    os.remove(os.path.join(apps, stale))
have(u_keep=("keepme", "1.0"), u_cur=("current", "2.0"))
registry({"apps": [{"uuid": "u-keep", "title": "Keep Me", "version": "1.5", "categories": ["Games"], "download": {"package": "keepme"}},
                   {"uuid": "u-cur", "title": "Current", "version": "2.0", "categories": "Tools", "download": {"package": "current"}}]})
store_catalog(None)
helper.dpkg_versions = lambda packages: {}
for name in os.listdir(cache):
    if name.startswith("slim-"):
        os.remove(os.path.join(cache, name))
helper.build_index()
cold = open(helper.INDEX).read()
aged(os.path.join(cache, "registry.json"), 30)
helper.build_index()
check("the public catalog's answer was kept", os.path.exists(os.path.join(cache, "slim-registry.json")), True)
helper.catalog_apps = lambda data: [][0]           # reading a catalog in full would now fail
helper.build_index()
check("and the index built from it is the same index", (open(helper.INDEX).read(), "u-keep\t1.0\t1.5" in cold), (cold, True))
helper.catalog_apps = real_catalog_apps
helper.dpkg_versions = real_dpkg

# --- an account where sudo asks for a password ---------------------------------
# A stand-in sudo that behaves as the real one does with no terminal: it checks a
# password given on standard input, and then remembers it for the process that
# started it (and for no other), until told to forget.
fake_bin, sudo_state, runtime = (os.path.join(work, d) for d in ("fake-bin", "sudo-state", "runtime"))
for d in (fake_bin, sudo_state, runtime):
    os.makedirs(d)
os.chmod(runtime, 0o700)
with open(os.path.join(fake_bin, "sudo"), "w") as out:
    out.write("""#!%s
import os, sys
state = os.environ["FAKE_SUDO_DIR"]
ticket = os.path.join(state, "ticket-%%d" %% os.getppid())
args = sys.argv[1:]
with open(os.path.join(state, "calls"), "a") as calls:
    calls.write(" ".join(args) + "\\n")
mode = open(os.path.join(state, "mode")).read().strip()
if args[:1] == ["-k"]:
    if os.path.exists(ticket): os.unlink(ticket)
    sys.exit(0)
if "-S" in args and "-v" in args:
    if mode == "refused":
        sys.exit("Sorry, user tester may not run sudo on this host.")
    if sys.stdin.readline().rstrip("\\n") != open(os.path.join(state, "password")).read():
        sys.exit("sudo: 1 incorrect password attempt")
    if mode != "every time": open(ticket, "w").close()
    sys.exit(0)
if args[:1] == ["-n"]:
    if not os.path.exists(ticket):
        sys.exit("sudo: a password is required")
    if args[1:] in (["-v"], ["true"]): sys.exit(0)
    os.execvp(args[1], args[1:])
sys.exit(2)
""" % sys.executable)
with open(os.path.join(fake_bin, "systemd-run"), "w") as out:
    out.write("""#!%s
import os, subprocess, sys
args, env = sys.argv[1:], dict(os.environ)
while args and args[0].startswith("--"):
    option = args.pop(0)
    if option.startswith("--setenv="):
        name, _, value = option[len("--setenv="):].partition("=")
        env[name] = value
subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, start_new_session=True)
""" % sys.executable)
for program in ("sudo", "systemd-run"):
    os.chmod(os.path.join(fake_bin, program), 0o755)


def sudo_is(mode, password="s3cret pass"):
    for name, value in (("mode", mode), ("password", password)):
        with open(os.path.join(sudo_state, name), "w") as out:
            out.write(value)
    for name in os.listdir(sudo_state):
        if name.startswith("ticket-") or name == "calls":
            os.remove(os.path.join(sudo_state, name))


def sudo_calls():
    try:
        return open(os.path.join(sudo_state, "calls")).read().splitlines()
    except OSError:
        return []


real_path = os.environ["PATH"]
os.environ.update(PATH=fake_bin + os.pathsep + real_path, FAKE_SUDO_DIR=sudo_state)
sudo_is("password")
check("sudo asks: it will not run a command as it is", helper.can_sudo(), False)
check("a wrong password is said to be wrong", (helper.authenticate("nope"), helper.can_sudo()), ("wrong", False))
check("the right one is taken, and sudo then runs commands for this process", (helper.authenticate("s3cret pass"), helper.can_sudo()), ("", True))
check("another process is not covered by it",
      subprocess.run([sys.executable, "-c", "import subprocess,sys; sys.exit(subprocess.run(['sudo','-n','true'],capture_output=True).returncode)"]).returncode, 1)
check("where sudo is not asking, a password is not checked at all", (helper.authenticate("anything"), [c for c in sudo_calls() if "-S" in c][2:]), ("", []))
helper.forget_sudo()
check("and it is forgotten when the work is done", helper.can_sudo(), False)
sudo_is("refused")
check("an account that may not use sudo at all", helper.authenticate("s3cret pass"), "refused")
sudo_is("every time")
check("a sudo set to ask every single time", helper.authenticate("s3cret pass"), "again")

# The password travels through a named pipe in the user's own runtime folder.
os.environ["XDG_RUNTIME_DIR"] = runtime
pipe = os.path.join(runtime, "ground0-auth-test")
os.mkfifo(pipe, 0o600)
os.environ["GROUND0_AUTH"] = pipe
import threading
sender = threading.Thread(target=helper.send_secret, args=(pipe, "p\u00e4ss w\u00f6rd"))
sender.start()
check("a password handed over arrives whole", helper.receive_secret(), "p\u00e4ss w\u00f6rd")
sender.join()
check("and the pipe is gone afterwards, with nothing left to read it from", (os.path.exists(pipe), "GROUND0_AUTH" in os.environ), (False, False))
plain = os.path.join(runtime, "ground0-auth-file")
with open(plain, "w") as out:
    out.write("from a file\n")
os.environ["GROUND0_AUTH"] = plain
check("only a pipe is read, never a file somebody left there", helper.receive_secret(), None)
os.remove(plain)
elsewhere = os.path.join(work, "ground0-auth-elsewhere")
os.mkfifo(elsewhere, 0o600)
os.environ["GROUND0_AUTH"] = elsewhere
check("and only in the user's runtime folder", helper.receive_secret(), None)
os.remove(elsewhere)
helper.SECRET_WAIT = 0.3
os.mkfifo(pipe, 0o600)
os.environ["GROUND0_AUTH"] = pipe
check("a password that never comes is not waited for for ever", helper.receive_secret(), None)
os.mkfifo(pipe, 0o600)
check("nor is a reader that never comes", helper.send_secret(pipe, "x"), False)
os.remove(pipe)
helper.SECRET_WAIT = 30

# The whole update, with the stand-in engine asking sudo the way 0Hero's does.
stand_in.can_sudo = helper.can_sudo
stand_in.registry_apps = lambda: [{"uuid": "u-good", "title": "Good", "version": "2.0", "download": {"package": "good"}}]
registry({"apps": stand_in.registry_apps()})
os.environ["GROUND0_DETACHED"] = "1"
helper.dpkg_versions = lambda packages: dict(stand_in.INSTALLED)
helper.finish_packages = lambda note=None: True
stand_in.INSTALLED["good"] = "1.0"
have(u_good=("good", "1.0"))
sudo_is("password")
check("an update with the right password runs", (helper.apply_updates({"u-good"}, "s3cret pass"), open(helper.LOG).read().splitlines()[-1]),
      (0, "RESULT ok 1 updated"))
check("sudo was asked to check it first and to forget it last",
      ([c for c in sudo_calls() if c != "-n true"][0], sudo_calls()[-1], helper.can_sudo()), ("-S -p  -v", "-k", False))
check("and the password was on no command line", [c for c in sudo_calls() if "s3cret" in c], [])
stand_in.INSTALLED["good"] = "1.0"
check("with a wrong one nothing runs and the launcher is told to ask again",
      (helper.apply_updates({"u-good"}, "nope"), open(helper.LOG).read().splitlines()[-1], stand_in.INSTALLED["good"]), (4, "ASK password wrong", "1.0"))
check("without one, as before: the plain reason", (helper.apply_updates({"u-good"}), open(helper.LOG).read().splitlines()[-1]),
      (4, "RESULT failed sudo asks for a password here; updates need it not to"))
sudo_is("refused")
check("an account that may not use sudo is told so", (helper.apply_updates({"u-good"}, "s3cret pass"), open(helper.LOG).read().splitlines()[-1]),
      (4, "RESULT failed this account may not use sudo"))
del os.environ["GROUND0_DETACHED"]
helper.dpkg_versions = real_dpkg
helper.finish_packages = real_finish

# From the launcher's side: the helper as a program, started twice.
engine = os.path.join(work, "engine")
os.makedirs(engine)
marker = os.path.join(work, "ran-as-root")
with open(os.path.join(engine, "zerohero_core.py"), "w") as out:
    out.write("""
import subprocess
class Update:
    uuid, title, package, have, new, status, error = "u-one", "One", "ground0-test-no-such-package", "1.0", "2.0", "", ""
def store_busy(): return False
def repair_pending(): return True
def can_sudo(): return subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0
def find_updates(): return [Update()]
def run_updates(ups, on_change):
    failed = []
    for u in ups:
        done = subprocess.run(["sudo", "-n", "touch", %r]).returncode == 0
        u.status, u.error = ("done", "") if done else ("failed", "sudo refused")
        on_change(u)
        if not done: failed.append(u)
    return failed
""" % marker)
program_env = dict(os.environ, GROUND0_ZEROHERO_DIR=engine)
program_env.pop("GROUND0_DETACHED", None)
program_env.pop("GROUND0_AUTH", None)


def as_program(arguments, typed=None):
    """Run the helper as the launcher does; the last line of the update log once it settles."""
    if os.path.exists(helper.LOG):
        os.remove(helper.LOG)
    subprocess.run([sys.executable, HELPER, "apply"] + arguments, env=program_env, timeout=60,
                   input=typed, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    last = ""
    for _ in range(300):
        try:
            last = (open(helper.LOG).read().splitlines() or [""])[-1]
        except OSError:
            last = ""
        if last.startswith(("RESULT", "ASK")):
            break
        time.sleep(0.1)
    return last


sudo_is("password")
program_env["GROUND0_ZEROHERO_DIR"] = os.path.join(work, "no-engine-here")
check("without 0Hero there is nothing a password could do, so none is asked for", as_program(["u-one"]), "RESULT failed 0Hero is not installed")
program_env["GROUND0_ZEROHERO_DIR"] = engine
check("the launcher asks for an update and sudo wants a password: it is told to ask", (as_program(["u-one"]), os.path.exists(marker)), ("ASK password", False))
check("it comes back with a wrong one: ask again", (as_program(["--password-stdin", "u-one"], "nope\n"), os.path.exists(marker)), ("ASK password wrong", False))
check("it comes back with the right one: the update runs, in its own unit, as root",
      (as_program(["--password-stdin", "u-one"], "s3cret pass\n"), os.path.exists(marker)), ("RESULT ok 1 updated", True))
time.sleep(0.3)
check("the password was on no command line, and nothing is left where it was passed",
      ([c for c in sudo_calls() if "s3cret" in c], os.listdir(runtime), sudo_calls()[-1]), ([], [], "-k"))
os.environ["PATH"] = real_path

# --- the check at every start of the home screen costs next to nothing ----------
quiet_bin, start_log = os.path.join(work, "quiet-bin"), os.path.join(work, "started")
os.makedirs(quiet_bin)
for program, body in (("systemd-run", "echo systemd-run >> %s\n" % start_log),
                      ("pgrep", "echo pgrep >> %s\nexit 1\n" % start_log),
                      ("dpkg-query", "echo dpkg-query >> %s\nprintf 'ii \\tfine\\n'\ncat %s 2>/dev/null\nexit 0\n"
                       % (start_log, os.path.join(work, "broken-packages")))):
    with open(os.path.join(quiet_bin, program), "w") as out:
        out.write("#!/bin/sh\n" + body)
    os.chmod(os.path.join(quiet_bin, program), 0o755)


def started():
    try:
        return open(start_log).read().split()
    except OSError:
        return []


with open(os.path.join(dpkg_dir, "status"), "w") as out:
    out.write("Package: fine\n")
for name in ("status", "updates", "info"):
    aged(os.path.join(dpkg_dir, name))
helper.DPKG_DIR = dpkg_dir
helper.cut_short = real_cut_short
os.environ["PATH"] = quiet_bin + os.pathsep + real_path
os.environ["XDG_RUNTIME_DIR"] = runtime
for name in ("unfinished.json", "heal.stamp"):
    if os.path.exists(os.path.join(cache, name)):
        os.remove(os.path.join(cache, name))
if os.path.exists(os.path.join(store, "pending-package.json")):
    os.remove(os.path.join(store, "pending-package.json"))
check("the first start asks dpkg once and starts nothing else", (helper.main(["heal"]), started()), (0, ["dpkg-query"]))
check("every start after that asks nobody at all", (helper.main(["heal"]), helper.main(["heal"]), started()), (0, 0, ["dpkg-query"]))
with open(os.path.join(work, "broken-packages"), "w") as out:
    out.write("iF \thalf-done\n")
with open(os.path.join(dpkg_dir, "status"), "w") as out:
    out.write("Package: fine\nPackage: half-done\n")
aged(os.path.join(dpkg_dir, "status"), 30)
check("dpkg's records change and a package is half installed: now the work is handed on",
      (helper.main(["heal"]), started()[1:]), (0, ["dpkg-query", "systemd-run"]))
os.remove(os.path.join(work, "broken-packages"))
aged(os.path.join(dpkg_dir, "status"), 20)
os.remove(start_log)
with open(os.path.join(store, "pending-package.json"), "w") as out:
    out.write("{}")
check("a Store record that is seconds old is an install just starting: left alone", (helper.main(["heal"]), started()), (0, ["dpkg-query"]))
aged(os.path.join(store, "pending-package.json"), 300)
check("an old one is handed on", (helper.main(["heal"]), started()), (0, ["dpkg-query", "systemd-run"]))
os.remove(os.path.join(store, "pending-package.json"))
os.environ["PATH"] = real_path
helper.DPKG_DIR = real_dpkg_dir
helper._dpkg.update(stamp=None, versions={}, owners={})

# --- the system's language setting does not change what is read or written -----
for stale in os.listdir(apps):
    os.remove(os.path.join(apps, stale))
with open(os.path.join(apps, "kana.desktop"), "w", encoding="utf-8") as out:
    out.write("[Desktop Entry]\nName[ja]=\u304b\u306a\u30a2\u30d7\u30ea\nComment=caf\u00e9 \u2014 \u6f22\u5b57\n"
              "Name=\u304b\u306a Reader\nExec=/usr/bin/kana\n")
with open(os.path.join(cache, "registry.json"), "w", encoding="utf-8") as out:
    json.dump({"apps": [{"uuid": "u-kana", "package": "kana", "version": "1.0", "category": "Tools",
                         "description": "\u6f22\u5b57\u3068\u304b\u306a caf\u00e9"}]}, out, ensure_ascii=False)
os.utime(os.path.join(cache, "registry.json"))
installed({})


def index_under(charmap, language):
    """The index as the helper writes it when started on a system set to that encoding;
    None when this machine cannot make such a setting to test with."""
    locales = os.path.join(work, "locales")
    os.makedirs(locales, exist_ok=True)
    name = "%s.%s" % (language, charmap)
    try:
        made = subprocess.run(["localedef", "-i", language, "-f", charmap, os.path.join(locales, name)],
                              capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if not os.path.isdir(os.path.join(locales, name)):
        return None
    environment = dict(os.environ, LOCPATH=locales, LC_ALL=name, LANG=name)
    environment.pop("PYTHONUTF8", None)
    probe = subprocess.run([sys.executable, "-c", "import locale; print(locale.getpreferredencoding(False))"],
                           env=environment, capture_output=True, timeout=60)
    if probe.stdout.strip().lower().replace(b"-", b"") == b"utf8":
        return None
    if os.path.exists(helper.INDEX):
        os.remove(helper.INDEX)
    run = subprocess.run([sys.executable, HELPER, "index"], env=environment, capture_output=True, timeout=120)
    if run.returncode != 0 or not os.path.exists(helper.INDEX):
        return "failed: %r" % run.stderr[-200:]
    with open(helper.INDEX, "rb") as written:
        return written.read()


helper.build_index()
with open(helper.INDEX, "rb") as written:
    expected = written.read()
check("a title in another script is kept as it is", "\u304b\u306a Reader".encode("utf-8") in expected, True)
tried = 0
for charmap, language in (("EUC-JP", "ja_JP"), ("BIG5", "zh_TW"), ("GB2312", "zh_CN"), ("EUC-KR", "ko_KR"),
                          ("ISO-8859-1", "en_US")):
    got = index_under(charmap, language)
    if got is None:
        continue
    tried += 1
    check("the index on a system set to %s is the one a UTF-8 system gets" % charmap, got, expected)
if not tried:
    print("helper: note: no other system encoding could be set up here, so that part was not tested")

# --- text from outside stays one line of plain text ---------------------------------
# An app's title comes from the catalog, and anyone can submit an app. The home screen
# reads the update log a line at a time and acts on how a line begins: a title with a
# line break in it could announce "RESULT ok" for an update that failed, or make the
# screen ask for the password. In a terminal, control codes in a title redraw the screen.
import types
hostile = "Nice\nRESULT ok 1 updated\r\nASK password\x1b[2J\u202e"
check("a line break, a control code and a text-direction mark become blanks",
      helper.plain(hostile), "Nice RESULT ok 1 updated ASK password [2J")
check("ordinary titles are left as they are, in any script", helper.plain("\u304b\u306a Reader 2"), "\u304b\u306a Reader 2")
check("and are cut to length", helper.plain("x" * 500, 24), "x" * 24)


class FakeUpdate:
    def __init__(self, uuid, title, package, have, new):
        self.uuid, self.title, self.package, self.have, self.new = uuid, title, package, have, new


fake_hero = types.SimpleNamespace(
    Update=FakeUpdate, SELF_PACKAGE="zerohero",
    registry_apps=lambda: [{"uuid": "u-evil", "title": hostile, "version": "2.0", "download": {"package": "evil"}},
                           {"uuid": "u-odd", "title": {"en": "Odd"}, "version": "2.0", "download": {"package": "odd"}}])
kept_view, kept_registry = helper.installed_view, helper.registry
helper.installed_view = lambda: {"/a.desktop": ("u-evil", "evil", "1.0"), "/b.desktop": ("u-odd", "odd", "1.0")}
helper.registry = lambda allow_fetch=True: []
found = {u.package: u.title for u in helper.wanted_updates(fake_hero, {"u-evil", "u-odd"})}
helper.installed_view, helper.registry = kept_view, kept_registry
check("a hostile title reaches the updater as one plain line", found.get("evil"), "Nice RESULT ok 1 updated ASK password [2J")
check("a title that is not text falls back to the package name", found.get("odd"), "odd")
with open(helper.LOG, "w"):
    pass
helper.log("STATUS 1/1 %s 1.0 -> 2.0" % hostile)
helper.log("RESULT failed 1 of 1 failed: %s" % hostile)
written = open(helper.LOG).read().split("\n")
check("each message is one line of the log, whatever is in it",
      (len(written), written[0][:14], written[1][:13], written[2]), (3, "STATUS 1/1 Nic", "RESULT failed", ""))
check("nothing in the log starts a line of its own with what the title carried",
      [l for l in written if l.startswith(("RESULT ok", "ASK"))], [])
for name in os.listdir(apps):
    os.remove(os.path.join(apps, name))
desktop("evil", Name="Ev\x1b[31mil", Exec="/usr/bin/evil --x")
registry({"apps": []})
installed({})
helper.build_index()
row = open(helper.INDEX).read().split("\n")[0].split("\t")
check("a launcher entry's name is cleaned for the list, its Exec line is not touched",
      (row[0], row[5]), ("/usr/bin/evil --x", "Ev [31mil"))

# --- the catalog download ----------------------------------------------------------
# HTTPS only (also after a redirect), no larger than a catalog can be, and only
# something that is a catalog takes the place of the copy on the card.
curl_dir = os.path.join(work, "curl-stand-in")
os.makedirs(curl_dir)
with open(os.path.join(curl_dir, "curl"), "w") as out:
    out.write("""#!/bin/sh
printf '%s\\n' "$@" > "$CURL_ARGS"
while [ $# -gt 1 ]; do [ "$1" = -o ] && cp "$CURL_BODY" "$2"; shift; done
""")
os.chmod(os.path.join(curl_dir, "curl"), 0o755)
curl_args, curl_body = os.path.join(work, "curl-args"), os.path.join(work, "curl-body")
kept_path = os.environ["PATH"]
os.environ.update(PATH=curl_dir + os.pathsep + kept_path, CURL_ARGS=curl_args, CURL_BODY=curl_body)
good = {"apps": [{"uuid": "u-new", "version": "3", "download": {"package": "newapp"}}]}


def download(body):
    """What Ground0's copy of the catalog holds after a download that brought `body`."""
    registry({"apps": [{"uuid": "u-old", "version": "1", "download": {"package": "oldapp"}}]})
    os.utime(helper.REGISTRY_CACHE, (time.time() - 86400, time.time() - 86400))
    with open(curl_body, "w") as out:
        out.write(body if isinstance(body, str) else json.dumps(body))
    return [a.get("uuid") for a in helper.registry()]


check("a catalog that downloads takes the old one's place", download(good), ["u-new"])
asked = open(curl_args).read().split("\n")
check("the download is HTTPS only, also after a redirect",
      [asked[asked.index(flag) + 1] for flag in ("--proto", "--proto-redir")], ["=https", "=https"])
check("and has a size limit", asked[asked.index("--max-filesize") + 1], str(helper.REGISTRY_LIMIT))
check("a download that is not a catalog leaves the old one in place",
      [download(body) for body in ("null", "[1, 2]", {"apps": []}, '{"apps": [', "<html>busy</html>")], [["u-old"]] * 5)
kept_limit = helper.REGISTRY_LIMIT
helper.REGISTRY_LIMIT = 40
check("so does one that is larger than a catalog can be", download(good), ["u-old"])
helper.REGISTRY_LIMIT = kept_limit
check("nothing is left behind by a refused download", os.path.exists(helper.REGISTRY_CACHE + ".part"), False)
os.environ["PATH"] = kept_path

# A card that cannot be written (full, read-only, failing): the update ends at once
# with an answer, never with a Python error, and the log is never what stops it.
import builtins
import errno
true_open = builtins.open


def card(error):
    def failing(file, mode="r", *a, **kw):
        if isinstance(file, str) and file.startswith(cache) and any(c in mode for c in "wax+"):
            raise OSError(error, os.strerror(error))
        return true_open(file, mode, *a, **kw)
    return failing


for name in ("ENOSPC", "EROFS", "EIO"):
    builtins.open = card(getattr(errno, name))
    try:
        answers = (helper.main(["apply", "u-any"]), helper.log("STATUS still here"))
    except BaseException as error:
        answers = repr(error)
    builtins.open = true_open
    check("an update on a card that answers %s stops with a plain answer" % name, answers, (5, None))
for stale in (helper.LOG, helper.PID):
    if os.path.exists(stale):
        os.remove(stale)
kept_run = helper.run_updates
kept_hand = helper.hand_over
helper.hand_over = lambda arguments, secret=None: False
helper.run_updates = lambda uuids, password=None, authenticated=None: 1 / 0
check("an update that breaks in a way nobody foresaw still ends with a RESULT line",
      (helper.main(["apply", "u-any"]), open(helper.LOG).read().splitlines()[-1][:14]), (2, "RESULT failed "))
helper.run_updates, helper.hand_over = kept_run, kept_hand
check("the update says which process it is, for the home screen to look after",
      open(helper.PID).read().strip(), str(os.getpid()))

if fails:
    print("helper: %d of %d checks FAILED" % (fails, checks))
    sys.exit(1)
print("helper: %d checks passed" % checks)
