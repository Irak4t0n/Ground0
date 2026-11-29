/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

// 1999 Online built into the launcher: its screens (Buddy List, Mailbox,
// MeshAmp, MonsterMesh, Mesh Space and the rest) run inside the launcher
// process, on their own LVGL screen, instead of as a separate app.
//
// This header is all the launcher sees. It names none of 1999 Online's types,
// so the launcher builds the same whether the suite is compiled in or not
// (GROUND0_SUITE is defined when it is).
#pragma once

#include <cstdint>

namespace ground0::suite {

// True when the suite is compiled in.
bool built_in();

// The screen an Exec line of the standalone app opens ("buddies", "amp", ...,
// "" for the app's own menu), or nullptr when the line is not 1999 Online.
// The returned pointer stays valid until the next call.
const char *slug_for_exec(const char *exec);

// Show a 1999 Online screen over the launcher. `slug` as above; an unknown one
// opens the menu. `skin` is a skin id to wear ("w95" ...), or empty/unknown to
// keep the one saved by 1999 Online. Returns false when nothing was opened.
bool open(const char *slug, const char *skin);

// A 1999 Online screen is in front and takes the keys.
bool active();

// One key from the launcher while active(): Linux key code, the character it
// types (0 for none), and pressed (1), released (0) or repeating (2).
void key(uint32_t key_code, uint32_t codepoint, int state);

// The user has backed out: the launcher's own screen is showing again. True
// once per close, so the launcher can refresh itself.
bool take_closed();

// Leave now (the launcher is forcing its home screen).
void close();

} // namespace ground0::suite
