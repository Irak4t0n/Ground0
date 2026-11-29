/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

// Included ahead of every 1999 Online source when it is built into the
// launcher (see ext_components/suite1999/SConstruct), so that none of its
// files has to change for that.
#pragma once

// The launcher's build configuration, which LVGL pulls in, defines DEBUG as a
// macro; 1999 Online's logger has a log level of that name. LVGL is included
// here first so that the macro exists, is removed, and cannot come back.
#include "lvgl.h"
#undef DEBUG

// What its own CMake build passes on the command line.
#define APP_NAME "1999Online"
#define APP_VERSION "0.2.1"
#define APP_SOURCE_ASSETS_ROOT "/usr/share/1999online"
