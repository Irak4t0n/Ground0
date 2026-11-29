/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: MIT
 */

// The launcher without 1999 Online compiled in: every call says "not here".
#include "ground0_suite.h"

namespace ground0::suite {
bool built_in() { return false; }
const char *slug_for_exec(const char *) { return nullptr; }
bool open(const char *, const char *) { return false; }
bool active() { return false; }
void key(uint32_t, uint32_t, int) {}
bool take_closed() { return false; }
void close() {}
} // namespace ground0::suite
