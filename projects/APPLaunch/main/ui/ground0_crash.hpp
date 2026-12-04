/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: MIT
 */

// When the launcher dies from a fault, leave a note of where: the signal and a
// backtrace, appended to ~/.cache/ground0/crash.log. systemd restarts the
// launcher either way; this is what makes a crash that happened once, on
// somebody else's device, something that can be found and fixed.
#pragma once

namespace ground0 {

// Call once, first thing in main().
void record_crashes();

} // namespace ground0
