# Ground0

[![Discord](https://img.shields.io/badge/Discord-join%20the%20community-5865F2?logo=discord&logoColor=white)](https://discord.gg/Mvbhvd7C9n)

A replacement home screen for the M5Stack **Cardputer Zero**. It runs on the stock launcher's codebase ([CardputerZero/launcher](https://github.com/CardputerZero/launcher), C++ and LVGL 9.5) and swaps the three-icon carousel for a home screen you can drive from the keyboard without scrolling for a minute to find an app.

![Home screen, list view](ground0/docs/home.png)

On the device ([video](ground0/docs/demo-device.mp4)):

![Ground0 running on a Cardputer Zero](ground0/docs/demo-device.gif)

## What it does

- **List and icon grid.** Six rows with a detail pane, or a 5x2 grid. `G` swaps.
- **Search.** Press `Space` and type. Results cover every app plus commands (switch the radio, start the HDMI desktop, pick a theme by name).
- **Lists.** Favourites, all apps, recents, updates, and one list per store category (Security, Radio & Comms, Hardware & IoT ...). `Tab` cycles.
- **Updates built in.** Apps with a newer store version get a dot. Update one app, or all of them, without leaving the home screen. Uses the 0Hero update engine when it is installed.
- **Radio switch.** One LoRa cap, several programs that want it. A status-bar chip shows whether MeshZero holds the radio (`MESH`) or it is free for apps (`FREE`). Apps that drive the radio themselves stop MeshZero when they open and hand it back when they close. From 0.2.18 that includes five more apps from the Store: CardMesh, APRSZero, Plai, MeshCore and LoRaDecoder.
- **Quick panel.** `Q` opens switches for the radio, the HDMI desktop, the keyboard handover to that desktop, lean boot, Wi-Fi and the Wi-Fi dongle.
- **Wi-Fi follows a USB dongle.** Plug a USB Wi-Fi adapter in (USB switch on Host). Ground0 tests it beside the built-in radio for about a minute, then moves the network you are on over to it, with the same settings and address, and disconnects the built-in radio. Unplug it, or let an app take it over (monitor mode, an access point), and the built-in radio reconnects by itself; when the app gives it back, the adapter is tested and used again.
- **Wi-Fi comes back by itself.** If Wi-Fi is on but has been on no network for about a minute, Ground0 joins your saved network again. NetworkManager gives a network up after one failed handshake (it takes that as a wrong password), which on a mesh with several access points under one name happens now and then; before this you had to reconnect by hand. Wi-Fi power saving is also switched off, which makes those failed handshakes rarer.
- **24 themes.** Ten originals and fourteen classic desktop skins from [1999 Online](https://github.com/GoatsAndMonkeys/1999-online). Themes change chrome, fonts and layout details, not only colours.

| Icon grid | Search |
|---|---|
| ![Grid](ground0/docs/grid.png) | ![Search](ground0/docs/search.png) |

| Updates | Quick panel |
|---|---|
| ![Updates](ground0/docs/updates.png) | ![Quick panel](ground0/docs/quick.png) |

![All 24 themes](ground0/docs/themes.png)

**[Feature tour with a clip of every feature](ground0/docs/SHOWCASE.md)** · [all clips as one video](ground0/docs/showcase.mp4)

## Keys

The Cardputer Zero has no arrow keys; in the launcher `F` `X` `Z` `C` act as up, down, left, right.

| Key | Action |
|---|---|
| `F` / `X` | Up / down |
| `Z` / `C` | Page up / down (left / right in the grid) |
| `Enter` | Open the app |
| `Space` | Search. `Tab` moves through results, `Esc` closes |
| `Tab` / `Shift+Tab` | Next / previous list |
| `V` | Favourite on / off |
| `G` | List / grid |
| `T` / `Shift+T` | Next / previous theme |
| `M` | Radio: MESH / FREE |
| `U` | Update the selected app |
| `Q` | Quick panel |

In the Updates list `Enter` updates the selected app and `A` updates all.

## Install

Run this on the device itself (its own keyboard, or SSH), with Wi-Fi connected. It downloads the package and installs it:

```
cd ~
wget -N https://github.com/Irak4t0n/Ground0/releases/latest/download/ground0_arm64.deb
sudo apt install ./ground0_arm64.deb
ground0 on
```

Then reboot once. These lines always fetch the newest release, so run the same lines again to update. Every version, with its notes, is on the [releases page](https://github.com/Irak4t0n/Ground0/releases). If you downloaded the `.deb` on another computer, copy it to the device first (SD card or `scp`) and run `sudo apt install` from the folder it is in.

Stuck on the install, or something not working? Ask in #help-desk on the [Chromeshore Signal Discord](https://discord.gg/Mvbhvd7C9n).

Ground0 takes the stock launcher's place in `APPLaunch.service`. The stock launcher is kept beside it (moved aside with `dpkg-divert`, so it still receives its own package updates).

| Command | Effect |
|---|---|
| `ground0 off` | Run the stock launcher |
| `ground0 on` | Run Ground0 |
| `ground0 status` | Show which one is running |
| `sudo apt remove ground0` | Remove Ground0 and restore the stock launcher |
| `ground0 console` | Show whether the console behind the launcher is held (see below) |

If Ground0 crashes five times within a minute, the stock launcher starts instead until the next boot or `ground0 on`.

**The console behind the launcher.** The Cardputer Zero logs its first console (tty1) in by itself, and that login shell sits behind the launcher. With no desktop running at boot (Lean boot), tty1 is the console the keyboard types into, so everything typed in the launcher or in an app was also typed into that shell, and Enter ran it. From 0.2.13 Ground0 holds that console instead: the login session stays, the keyboard input is thrown away. It applies from the first boot after installing. For a shell use SSH or another console (`Ctrl+Alt+F2`). `ground0 console shell` hands tty1 back as a normal shell; `ground0 console hold` holds it again. A console that asks for a password, and a device that boots into the desktop, are left alone.

The package adds a sudo rule file (`/etc/sudoers.d/ground0`) so the switches work without a password. It allows members of the `sudo` group to start and stop `meshzero.service`, to enable and disable `lightdm.service`, and to run Ground0's own Wi-Fi helper (`/usr/lib/ground0/ground0-wifi`) with its fixed commands. Nothing else.

## Optional pieces

| Feature | Needs |
|---|---|
| Updates | 0Hero from the store |
| Radio switch | MeshZero (`meshzero.service`), or any unit named in the `radio_unit` setting |
| HDMI desktop, keyboard handover | [Desk Mode](https://github.com/InstantComet/cz-desk-mode) from the store |
| Wi-Fi switch, Wi-Fi on a USB dongle | NetworkManager (`nmcli`) |

A row whose piece is missing says so instead of doing nothing.

**Wi-Fi on a USB dongle** is on by default and has its own row in the quick panel. It is handled by a small system service that reacts when an adapter is plugged in or pulled out, so it keeps working even if the launcher is not running. The built-in radio is not given up until the adapter has joined the network, held the connection and kept answering from the gateway for 30 seconds (about a minute in all). An adapter that fails that test, or drops out later, is left alone (the row shows it as unstable) and the built-in radio carries on; press Enter on the row to test it again.

**Wi-Fi comes back by itself.** A timer (`ground0-wifi-keep.timer`) checks once a minute. When Wi-Fi is switched on but the radio carrying it (the built-in one, or the dongle when Wi-Fi has moved there) has sat on no network for about a minute, it asks NetworkManager to join a known network again, and logs it (`journalctl -t ground0-wifi`). Away from any known network it tries every five minutes instead. It leaves alone Wi-Fi that is switched off, a radio you disconnected yourself, an adapter lent to an app, and anything in monitor mode. Turn it off with `sudo systemctl disable --now ground0-wifi-keep.timer`.

**Wi-Fi power saving off.** The package adds `/usr/lib/NetworkManager/conf.d/20-ground0-wifi-powersave.conf`. With power saving on, the Cardputer Zero's built-in radio misses handshakes while it sits idle. It costs a little battery; to turn power saving back on, put `wifi.powersave = 3` in a `[connection]` section of a file of your own under `/etc/NetworkManager/conf.d/`. It takes effect the next time Wi-Fi connects.

**Apps that want the adapter for themselves.** Some tools (Marauder, for one) only take a Wi-Fi adapter that is idle and refuse one that is carrying a connection. Before Ground0 starts one of those it moves Wi-Fi back to the built-in radio and leaves the adapter disconnected; when you are back on the home screen it moves Wi-Fi to the adapter again, without repeating the test if the adapter was never unplugged. An app is one of these when its `.desktop` file says `X-Ground0-WifiAdapter=idle`, or when it is in the `dongle_apps` setting (default `marauder,marauder_cardputerzero,zerogotchi,lokicz,lokictl,quartermaster,raspyjack,run-raspyjack.sh`).

The package also sets one driver option for MediaTek USB adapters (`mt76_usb disable_usb_sg=1`, in `/usr/lib/modprobe.d/ground0-mt76-usb.conf`). Without it those adapters reset themselves on the Cardputer Zero's USB port after a few seconds of traffic; it takes effect the next time the adapter is plugged in or the device boots.

**Lean boot** stops the Raspberry Pi desktop (LightDM) from loading in the background at boot. On the Cardputer Zero's 352 MB of RAM that desktop holds roughly 50 MB. With Desk Mode installed, the HDMI desktop still starts when you ask for it.

## Settings

Ground0 keeps its settings in its own file, `~/.config/ground0/settings`: one `key=value` per line, and a key that repeats is a list. It never writes the stock launcher's `config.json`. (Versions before 0.2.10 kept these as `ground0_*` keys in that file; they are still read from there until a key is first saved in the new place.) Edit the file by hand if you like; keys Ground0 does not know are left alone.

| Key | Meaning |
|---|---|
| `theme`, `view`, `tab` | Theme, `list` or `grid`, the list that was open last |
| `fav`, `recent` | One app name per line |
| `radio_unit` | Mesh daemon unit (default `meshzero.service`) |
| `radio_free` | Apps that need the radio free, comma-separated |
| `radio_mesh` | Apps that need the mesh daemon running |
| `radio_restore` | `1`: start the daemon again when a free-radio app closes |
| `dongle_apps` | Apps that take a USB Wi-Fi adapter for themselves |

In the three app lists an app is matched, whole and without regard to case, by its name, by the name of its `.desktop` file, or by the file name of the program in its `Exec` line. Setting one of them replaces Ground0's built-in list.

### For app authors

An app can say what it needs in its own `.desktop` file, and Ground0 then does the right thing without having to know the app by name:

| Key | Values | Effect |
|---|---|---|
| `X-Ground0-Radio` | `free`, `mesh`, `none` | `free`: the mesh daemon is stopped before the app starts and started again afterwards. `mesh`: it is started first. |
| `X-Ground0-WifiAdapter` | `idle`, `none` | `idle`: a USB Wi-Fi adapter is left disconnected for the app (monitor mode and the like) and Wi-Fi moves to the built-in radio while it runs. |

`none` switches off what Ground0's lists would otherwise do for that app. Other launchers ignore these keys.

### Living beside the stock launcher

- The stock launcher package (`applaunch`) stays installed and keeps updating. Its program is kept as `M5CardputerZero-APPLaunch.stock`; an update to it lands there and does not replace Ground0.
- If Ground0 dies right after starting five times in a row (for example after a system update removed something it needs), the stock launcher starts in its place until the next boot or `ground0 on`. Restarts that are further apart, such as updates that restart the home screen, do not count.
- If Ground0 ever crashes, it notes where in `~/.cache/ground0/crash.log` before the system restarts it. `ground0 status` says when there is something in that file; attach it to a bug report.
- From 0.2.16 the home screen no longer dies now and then two seconds after it starts. The cause was in the launcher code Ground0 is built on: the start-up sound reported back to the screen from another thread without taking the screen's lock (`projects/APPLaunch/main/lvgl/lv_async.c` has the details and the fix).
- 0.2.16 also fixes a second, rarer way to die at start, from the same underlying code: the thread that loads the system sounds was started before the sound player had finished setting itself up (`ext_components/cp0_lvgl/src/cp0/cp0_audio_system_sound_player.cpp`).
- From 0.2.16 an app whose icon is a very large picture gets the generic icon instead of stalling the home screen: a 6000 x 6000 PNG can be a 150 KB file, yet it unpacks to 144 MB of pixels and opening it takes about twice that. Pictures up to about 1024 x 1024 are shown as before.
- From 0.2.16 a failed internal check in the screen library ends the launcher, so it is started again within seconds and `~/.cache/ground0/crash.log` says where. Before, the screen froze until the power was cut (`projects/APPLaunch/main/lvgl/ground0_lv_assert.h`).
- App icons Ground0 cannot read are shown as the launcher's generic icon.
- Categories and update marks follow the Store: they refresh when an app is installed, removed or updated, and when you come back from an app.
- From 0.2.14 the Updates list goes by what is really installed (the system's package database), not by the Store's own note of it, so an app that did update no longer stays in the list. An update runs apart from the home screen, so a package that restarts the home screen while installing no longer cuts its own install short; and an install that was cut short (power lost, for example) is finished the next time Ground0 starts.
- From 0.2.15 an update is checked after it installs ("Updated" means the new version is really there), only one update runs at a time, and the time limit is on silence rather than on the whole run, so updating many apps in one go is not cut off.
- From 0.2.17 the Updates list and the updater decide from the same facts, so an app can no longer sit in the list while the updater answers "nothing to update". Both go by the Store's own catalog (what the Store can install; Ground0's copy of the public catalog only tells it when to have the Store look again), and both find an app's installed version through the package that owns its launcher entry when the Store's record does not name the package. When the updater does find nothing to do, the list is rebuilt there and then.
- From 0.2.18 an account where `sudo` asks for a password can update from the home screen too: Ground0 asks for the password (three tries, Esc cancels) and hands it to `sudo` once. It is passed through pipes only, never written to a file, a command line or the environment; `sudo` remembers it for the one process doing the update and is told to forget it when the update ends. Accounts where `sudo` does not ask, such as the Cardputer Zero's default one, see no change.
- From 0.2.18 the background work behind the home screen is much lighter. Building the list of categories and updates took about 1.2 seconds and 50 MB of memory on a Cardputer Zero with 150 apps; it now takes about half a second and 18 MB. The check for an interrupted install at every start went from about 1.1 seconds to a quarter of a second. What changed: the answers worked out from the two catalogs and from `dpkg` are kept next to the index and used again only while the file they came from is unchanged (which file, its size and its time are compared every time, and nothing is kept for a file written in the last two seconds); versions are ordered by Ground0 itself, by `dpkg`'s rules; and the helper starts without the parts of Python it does not use.
- 0.2.18 also stops hiding an update whose version differs only in a word after the numbers (`0.1.2-m5stack1` to `0.1.2-m5stack2`, or `1.0` to `1.0a`). Those were taken for two spellings of one version, which is meant for cases like `1.0` and `1.0.0`.
- From 0.2.18 the categories and updates work whatever text encoding the system is set to. On a system set to an older East Asian encoding (EUC-JP, Big5, GB2312, EUC-KR) the list could not be built at all, and under GB18030 it showed no updates and put most apps under "Other". UTF-8 systems, the usual case, were never affected.
- From 0.2.19 an update check is no longer taken for an install. With an update checker installed that runs `apt-get -s upgrade` in the background (a simulation: it installs nothing and holds no lock), Ground0 saw "apt-get is running" and kept its hands off. On a busy Cardputer Zero that check ran for a quarter of an hour after each start, and for all that time an install that had been cut short was neither finished nor waited for: every update ended with "the Store has an unfinished transaction". Only a real install now counts (`dpkg`, or `apt` installing or removing something).
- From 0.2.19 the screen says when an interrupted install is being finished. That happens by itself after a start and can take minutes (one app's install script was measured at nine), and until now nothing showed it, so the device looked idle and was switched off again in the middle. A notice names the app, and the foot of the home screen reads "Finishing install: <app> - don't switch off" until it is done. An update started in those minutes waits for it and says so, instead of failing; and when somebody else's install is running at the start, the repair waits for that to end instead of leaving things until the next start.
- From 0.2.19 apps whose install takes minutes go last in a batch, with the time to expect in the status line ("~6 min"). Ground0 times each install on the device and goes by that (`~/.cache/ground0/install-times.json`); an install that had to be finished after an interruption counts as a slow one. The quick updates are then done whatever happens during the long one. A package that a failed install left half set up is finished at the end of the batch rather than at the next start.
- 0.2.20 is built on the stock launcher's 0.6.112 code (it was the late November code before): its fixes to keyboard detection and recovery, the optional six-digit PIN on the lock screen, the reworked hand-over of the screen to apps and back, a terminal that starts the account's own shell, and Chinese app names are all in Ground0 now. It works with older `applaunch` packages too; the Settings pages for things a package brings itself need the matching one. The Enter key on the number pad of an external keyboard works on the home screen as well.
- 0.2.21 is a round of security fixes. An app's title is its author's text and reaches Ground0 through the catalog. The update log, which the home screen reads a line at a time, took a title as it came: one with a line break in it could write a line of its own there, and so report "updated" for an update that had failed, or make the screen ask for the password. Titles and messages are now one line of printable characters everywhere they are shown or logged. The catalog download is HTTPS only (also after a redirect), limited to 16 MB, and only something that is a catalog replaces the copy on the card. The start wrapper no longer falls back to `/tmp` for its crash-loop count when there is no runtime folder: `/tmp` is shared, and a file planted there could switch Ground0 off or be followed to another file. With no home folder set, settings are not kept in `/tmp` either. The crash log is created readable by its owner only, and never through a link.
- In this branch, 0.3.0~pre10 also makes the MonsterMesh relay wait after any bad ending, not only an unreachable broker: with a library missing or an error in the relay, the daemon started it again without pause.
- In this branch, 0.3.0~pre9 also takes about 45 MB off MonsterMesh in its usual mode (MQTT, no LoRa cap). The relay loaded the whole Meshtastic client to use three message definitions; it is now started through `mm-lean.py`, which loads only those (45 MB to 32 MB resident). The TLS doorway is needed only while the radio is in use, but ran always and carried the relay's libraries besides (31 MB, most of it pushed to swap); it now runs only with the radio on, and asks for the broker's address in a process that ends. When the broker cannot be reached, the relay used to be started again every minute without end; the next try now waits, half a minute at first and up to ten, in a process that has loaded nothing. When memory runs out, the mesh helpers are stopped before the home screen and the app in front (they restart by themselves).
- In this branch, 0.3.0~pre5 also fixes the MonsterMesh daemon it ships: one over-long packet published on the MonsterMesh MQTT topic, by anyone with the broker's shared login, stopped the daemon (it was restarted and could be stopped again); a daycare beacon with an impossible party count made it read outside its buffers; and neither the relay nor the TLS doorway insisted that the broker's certificate was the broker's. Details and the patches are in `ground0/monstermesh/README.md`.
- 0.2.22 is a round of stability fixes, found by pressing keys at random at a build that reports every memory mistake the moment it happens (about 10,000 key presses). One turned up, in the stock launcher's own Settings page: leaving Settings while its list was still scrolling made the home screen read memory it had already given back, which is the kind of mistake that can take a program down without warning (on the one Cardputer Zero it was tried on, 31 times in a row, it happened to do no harm). The list is now cut loose from the page before the page goes. The other fix of this round is in 0Hero 1.0.5, which the Updates list installs through: an update no longer hangs when an app's install script leaves a program running. A new test (`ground0/tests/test-patches.sh`) checks that the fixes Ground0 carries inside the stock launcher's files are still there after a new stock version is merged. In this branch (0.3.0~pre6) the same test also went through the 1999 Online screens.
- 0.2.23 is a round on speed, measured on a Cardputer Zero first. Keys already answered within a frame and an app started within a tenth of a second, so the time was going elsewhere: the home screen, doing nothing, kept the main loop turning about 150 times a second. Three animations nobody could see were behind it. The stock "Loading..." overlay is only ever hidden, and its spinner went on turning for as long as the launcher ran; it now turns only while it shows. And the stock home screen, which Ground0 covers completely, went on animating its battery icon whenever the device was plugged in, with that corner of the screen drawn again thirty times a second; Ground0 now hides the stock widgets it covers. Measured idle on the device: the home screen's own work went from 4.7% of a processor core to about 1.5%, and its system calls from about 1,200 a second to under 300. (The stock launcher's open sound stream, kept ready for key sounds, costs more than that again and is left as it is.) 0Hero 1.0.6 starts a tenth of a second sooner.
- 0.2.24 is a round on compatibility: Ground0 was checked against the current stock launcher (still 0.6.112), every launcher entry on a Cardputer Zero with 200 apps, the 154 apps that have come to the Store since the radio lists were last gone through, Python 3.11 to 3.13 and other shells and languages. Two things changed. An app whose launcher entry names its program without a folder (`Exec=cardbmx`) was refused by the stock rule for launcher entries, so it was installed and never appeared on the home screen; such a name is now accepted when a program of that name is installed in one of the system's program folders (/usr/bin and the like, fixed, not taken from PATH). And the Wi-Fi row of the quick panel named the network through `iwgetid`, a program from a package Ground0 never asked for; where it is missing, NetworkManager is asked instead. The package now also says that it needs `procps`.
- 0.2.25 is a round on memory, size and staying up, measured on a Cardputer Zero (414 MB) first. The home screen itself is small (about 12 MB of its own), so nothing was cut there. What cost memory was reading the Store's catalog: Python read the whole file as text, 500 apps with every description and screenshot address, to use four fields of each. Ground0's helper and 0Hero 1.0.7 now keep only those fields while the file is being read; 0Hero's reading of the catalog went from 53 MB to 23 MB. For the day memory does run out, the kernel stops one program to free some, and every program of the user stood equal; the home screen now has the best standing a user's program can have, so it is the last one to go. The launcher's file is 22 MB on the card because it keeps the names of its functions; they are not loaded into memory, they are what makes a crash note readable, and they stay.
- 0.2.26 is a second round on staying up. The device's own records came first: three days, four starts, no crash, no restart of the home screen, nothing stopped for want of memory. Another 9,000 random key presses at the build that reports every memory mistake found none. So this round went after what happens when things around Ground0 fail, by making every write to the card fail in turn (full, read-only, failing). One case turned up: an update started on such a card ended in a Python error, and the home screen went on showing "Updating" for up to twenty minutes with the Updates list blocked. The updater now stops at once with a plain answer, its log can no longer be what stops it, and any error nobody foresaw still ends in a result line. The same wait followed an updater that was stopped from outside (out of memory, a kill); it now says which process it is, and the home screen gives the list back two minutes after that process is gone. 0Hero 1.0.8 has the matching fix on its side.
- Commands Ground0 reads from (`systemctl`, `nmcli`) are run in English, so a system set to another language behaves the same.

## Build

Ground0's code lives in `projects/APPLaunch/main/ui/ground0_*` plus small hooks in the launcher page. The build is the upstream one; see [README.upstream.md](README.upstream.md) for the SDK setup.

```
cd projects/APPLaunch
# simulator (Linux, SDL2)
export CONFIG_DEFAULT_FILE=linux_x86_sdl2_config_defaults.mk CONFIG_REPO_AUTOMATION=1
scons -j8
# device (cross-compile, aarch64)
export CardputerZero=y CONFIG_REPO_AUTOMATION=y
scons -j8
# package
# with the MonsterMesh daemon (this branch): build it, then pass it as the fourth argument
../../ground0/monstermesh/build-mmd.sh mmd-build
../../ground0/packaging/build-deb.sh dist/M5CardputerZero-APPLaunch 0.3.0~pre10 . mmd-build/mmd
# Ground0's own tests (a C++17 compiler; no root, no Cardputer, no Wi-Fi adapter)
sh ../../ground0/tests/run.sh
```

Simulator switches for testing without the hardware: `GROUND0_RADIO_SIM=mesh|free`, `GROUND0_DESK_DIR=<folder>`, `GROUND0_HDMI_SIM=1`, `GROUND0_LEAN_SIM=0|1`, `GROUND0_APPS_DIR=<folder>`.

## Credits

- **[CardputerZero/launcher](https://github.com/CardputerZero/launcher)** by M5Stack, MIT. Ground0 is built on it and keeps its settings pages, terminal, app runner and platform layer.
- **[1999 Online](https://github.com/GoatsAndMonkeys/1999-online)** by GoatsAndMonkeys. The fourteen classic skins come from its skin table, used with the author's permission.
- **[Desk Mode](https://github.com/InstantComet/cz-desk-mode)** by InstantComet, MIT. Ground0's HDMI rows drive its daemon.
- **Fonts**, all under the SIL Open Font License: VT323, Press Start 2P, Chakra Petch, Orbitron, Share Tech Mono, Saira Stencil One. Licence texts are in `projects/APPLaunch/APPLaunch/share/font/ground0/`.
- Third-party components of the upstream launcher are listed in [`LICENSES/`](LICENSES/README.md).

The classic skin names are trademarks of their owners and are used only to describe what each skin resembles.

## Licence

Ground0's source code is MIT, the same as the upstream launcher ([LICENSE](LICENSE)).

The **compiled** launcher links one GPL-3.0-only component from upstream (tree.hh), so the binary package is distributed under the GNU GPL version 3, with this repository as its source. The full picture, including the 1999 Online skins and the fonts, is in [ground0/NOTICE.md](ground0/NOTICE.md).

## 1999 Online built in (work in progress, branch `merge-1999`)

GoatsAndMonkeys' [1999 Online](https://github.com/GoatsAndMonkeys/1999-online) is compiled
into the home screen on this branch: a 1999 Online tab, Buddy List, Mesh Space, MeshAmp,
MonsterMesh and Mailbox as built-in screens, and the number row (`1`-`0`) to open them
from anywhere. See [`ground0/suite/`](ground0/suite/README.md) for how it is put together
and the licence of the combined build (GNU GPL version 3), and
[`ground0/monstermesh/`](ground0/monstermesh/README.md) for the MonsterMesh daemon, which the
package installs switched off (`ground0 monstermesh on`).
