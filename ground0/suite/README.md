# 1999 Online, built into Ground0

This folder is where [1999 Online](https://github.com/GoatsAndMonkeys/1999-online)
by GoatsAndMonkeys is compiled into the Ground0 home screen, so Buddy List,
Mesh Space, MeshAmp, MonsterMesh and Mailbox open as part of the home screen
itself instead of as separate programs.

| Path | What it is |
|---|---|
| `1999-online/` | git submodule: 1999 Online, pinned to v0.2.1 (`896c0d0`) |
| `monster_mesh/` | git submodule: the MonsterMesh engine, pinned to tag `1999online-0.2.1` (`5f524d7c8`) |
| `include/ground0_suite.h` | the only header the launcher sees |
| `host/ground0_suite.cpp` | runs his screens inside the launcher (replaces his `application.cpp`) |
| `host/ground0_suite_none.cpp` | stand-in used when the sources are missing or `GROUND0_SUITE=0` |
| `../../ext_components/suite1999/` | the build component |

His sources are used unchanged. Fetch them with:

    git submodule update --init ground0/suite/1999-online ground0/suite/monster_mesh

## On the home screen

- A **1999 Online** tab with ten tiles. The number row opens them from any
  list: `1` Buddy List, `2` Mesh Space, `3` MeshAmp, `4` MonsterMesh,
  `5` Mailbox, `6` Programs, `7` Find, `8` Updates, `9` Control Panel, `0` Skins.
- The five screens are also listed as ordinary entries (All apps, Recent,
  favourites, search). Esc returns to the home screen.
- The standalone `1999online` package still works beside it.

## Licence

1999 Online and the MonsterMesh engine are GPL-3.0, and the launcher already
links tree.hh (GPL-3.0-only). A launcher built with them compiled in is
therefore distributed under the **GNU GPL version 3** as a whole (see
`COPYING`; the package installs it and the notices under
`/usr/share/doc/ground0/`). Ground0's own files keep their MIT notices and can
still be used under MIT in a build without the suite (`GROUND0_SUITE=0`).

## Status

Built and exercised in the simulator and on one Cardputer Zero. The `.deb`
carries the tile icons, the MeshAmp buffering and the MonsterMesh daemon (see
`../monstermesh/`). His screens use a system font (`fonts-dejavu-core`) and
keep their own skin when Ground0 is on a theme his table does not have.
