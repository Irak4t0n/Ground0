# 1999 Online inside Ground0: architecture plan (draft for review)

Branch `1999-online`. Goal: the Cardputer Zero boots into a "1999 Online"
desktop. Ground0 stays the launcher (MIT). 1999 Online stays a separate GPL-3.0
program that Ground0 only executes, so the two licences never mix in one binary.

## Constraints

- Screen 320x170, LVGL 9.5. Keys: F/X/Z/C (and `;` `.` `,` `/`) move;
  Sym+1..0 send F1..F10 (the TCA8418 keymap's Sym layer, `linux,keymap2`;
  Fn+1..0 is the punctuation layer). Space is search, Tab changes the list tab.
- Radio: both programs talk to MeshZero at 127.0.0.1:4403. Ground0's radio
  handoff (`X-Ground0-Radio=mesh|free|none`) already decides who owns it.
- Ground0 rules (AGENTS.md): no edits to generated/page_app.h, no submodule
  pointer changes, stage files one by one.
- Ground0's existing list/grid home, themes, search, quick panel and updater
  must keep working. The desktop is a new home view, not a rewrite.

## 1. The suite declares its entry points (no slugs in Ground0)

Instead of hardcoding 1999 Online screen names in Ground0, the suite's
.desktop file lists them as standard freedesktop Desktop Actions:

```ini
[Desktop Entry]
Type=Application
Name=1999 Online
Exec=/usr/bin/1999online
Icon=share/images/1999online.png
X-Ground0-Radio=mesh
Actions=buddies;space;amp;monstermesh;mailbox;
X-Ground0-Desk=buddies;space;amp;monstermesh;mailbox;

[Desktop Action buddies]
Name=Buddy List
Exec=/usr/bin/1999online --screen buddies --exit-on-back
Icon=share/images/1999online-buddies.png
```

Ground0 changes:

- `DesktopEntry` gains `std::vector<DesktopAction> actions` (id, name, icon,
  exec), parsed from `[Desktop Action <id>]` sections named in `Actions=`.
  The same size limits and control-character checks apply as for the main
  entry. An action without Name or Exec is dropped.
- `X-Ground0-Desk` (optional) says which actions the app offers for the
  desktop and in what order. Absent means none.
- Any app can do this; nothing is specific to 1999 Online.
- `X-Ground0-DeskTile=true` makes the whole app a tile (key `app:<id>`),
  before its action tiles. 1999 Online uses this: it installs one .desktop per
  screen (`1999online --screen <slug> --exit-on-back`), so Buddy List, Mailbox,
  MeshAmp, MonsterMesh and Mesh Space are separate apps on the OS.

Launching an action: `Launch::launch_app()` calls the app's `launch` lambda,
which captures the main Exec. Two options:

- A. `Launch::launch_app(const std::string *exec_override)`: the override
  replaces the Exec line for this one launch. Explicit, no hidden state.
- B. Keep the current one-shot `set_next_exec_args()` that appends args.
  Already written but untested. Hidden state that must be cleared on every
  path; it can only append, not replace.

Plan: A. The radio and Wi-Fi handoff (`radio.need_for(name, exec)`) gets the
action's exec, so it still sees `X-Ground0-Radio` from the parent entry.

## 2. Desktop model and view (new files)

`ground0_home.cpp` is already 1,832 lines, so the new code goes in new files
that `Ground0Home` owns:

- `ground0_desk.hpp/.cpp`: `DeskTile {kind: AppAction|Command; app index;
  action id; command id; label; icon}`. Built from the app list (the
  X-Ground0-Desk actions of installed apps) plus Ground0's own tiles: Programs,
  Find, Updates, Control Panel, Skins. Pure data, no LVGL, unit tested in
  `ground0/tests/test_desk.cpp`.
  Order and pins are stored in the settings key `desk` (a comma list of
  `app-id:action` or `cmd:name`), so a user or a later package can change them.
- `ground0_desk_view.cpp`: draws the 5x2 tile grid (64x60 cells, 36 px icon)
  with the existing theme helpers. If an action's Icon is missing it falls back
  to the parent app's icon.
- `ground0_fbar.hpp/.cpp`: the bottom F-key bar. A generic widget:
  `set_slots(std::vector<FSlot>{label, id})` and `page()`. 5 slots of about
  61 px plus a ">" marker when there are more pages. Bevelled or flat by theme.
  It replaces the footer hint, except while searching.
- `ground0_status.hpp/.cpp` (phase 2): the status bar reads an optional
  status file the suite writes (see section 5).

`Ground0Home` gains `enum class Mode { Desk, Programs }`. The desktop is home.
Programs is today's list/grid with its tabs. Esc or Backspace in Programs
returns to the desktop. Find opens search from either mode and Esc returns to
where it came from.

Keys on the desktop: arrows move with wrap (±1, ±5), Enter launches,
F4..F8 (Sym+4..8, the keys under the bar) press bar slots, Tab pages the bar, Space is Find, Q/M/T as now. Digits
1..5 are not used as F-keys, because they would clash with typing to search.

Bar pages:
- Desktop: [Buddy] [Mail] [Find] [Progs] [Panel] / [Skins] [Radio] [Update]
  [HDMI] [WiFi]. The Buddy and Mail slots come from desk tiles, so they are
  absent when the suite is not installed.
- Programs: the list tabs, 4 per page, then [Desk].

Wordmark: "1999 0nline" with the accent colour on the "0", replacing
"GROUND0". It is shown only when the setting `brand=1999`. That is the default
in the 1999 Online image, and stock Ground0 keeps its name.

Skins: with `brand=1999` the desktop starts in the Windows 95 skin (unless a
theme is saved), and T, Shift+T and the Skins tile cycle only the 14 1999
Online skins (the theme rows marked `retro`). Find still lists every theme.

The desktop bar holds the first two app tiles in tile order (so the saved
`desk` order picks them), then Find, Programs, Panel, Skins, Radio, Updates,
HDMI and Wi-Fi.

## 3. 1999 Online side (GPL repo)

- `--exit-on-back` (done, untested): with `--screen`, backing out of the root
  screen quits, so the user lands back on the Ground0 desktop.
- The .desktop template gets the Actions sections and `X-Ground0-Radio=mesh`.
- Suite-internal launcher stays for running it standalone.

## 4. Build and test

- Device: `scons` with the CP0 profile (unchanged).
- Mac: `projects/CardputerZero-Emulator` (CMake). It was broken on current
  macOS (`environ`, `execvpe`, `st_mtim` in ground0_system.cpp); fixed with
  shims in the emulator's forced include `src/emu_compat.h`. On macOS the cp0
  runtime is linked into the app library, so the emulator calls its `init_*`
  functions itself. `GROUND0_SETTINGS=<file>` with `brand=1999` shows the
  desktop. `EMU_CTL=<file>` (separate dev-aid commit) scripts keys and
  snapshots.
- Unit tests: `sh ground0/tests/run.sh` plus a new test_desk.cpp and
  desktop_entry action parsing tests.

## 5. Later phases (direction only)

- **Status and badges:** 1999 Online writes
  `$XDG_RUNTIME_DIR/1999online/status` (key=value: mesh=up, unread=3).
  Ground0 polls it once a second (stat mtime first) for the MESH indicator and
  the unread count on the Buddy and Mail tiles. A file, not a socket, so
  neither program depends on the other running. Later, a small 1999 Online
  background daemon owns the mesh connection so messages arrive while other
  apps run ("You've got mail").
- **Package manager:** no new package database or resolver. The backend stays
  the Store registry, the 0Hero engine and apt. `ground0-helper.py` becomes the
  only program that touches packages: add `list --json`, `install`, `remove` and
  progress lines to the `apply` it already has. Every front end is a skin over
  that helper: a late-90s "Add/Remove Programs" screen on the palmtop (the
  Updates tile), and the same on the HDMI desktop. 1999 Online is published in
  the Store registry, so it installs and updates like any other app.
- **One skin table:** skins as data files (`/usr/share/1999online/skins/*.ini`:
  colours, bevel style, fonts, wallpaper) read by Ground0's theme code and by
  1999 Online, so the launcher, the suite and the HDMI desktop look the same.
  Until then Ground0 themes and suite skins are matched by name.
- **HDMI desktop:** the same desk model rendered at a larger size.

## Open questions for review

1. Desktop Actions plus X-Ground0-Desk, or a simpler Ground0-only tile list?
2. Exec override (A) or appended args (B)?
3. Is it right to split Ground0Home into desk, view and fbar files?
4. Status file vs D-Bus or socket for badges.
5. Anything that breaks Ground0's existing behaviour, tests or the updater.
