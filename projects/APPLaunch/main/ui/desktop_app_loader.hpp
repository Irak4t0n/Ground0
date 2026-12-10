/*
 * SPDX-FileCopyrightText: 2026 M5Stack Technology CO LTD
 *
 * SPDX-License-Identifier: MIT
 */

#pragma once

#include <cstddef>
#include <list>

struct app;

// A guard against a runaway applications folder, not a product limit. It was
// 128, and the launcher keeps the oldest entries: on a device with more store
// apps than that, the newest installs and every freshly updated app silently
// disappeared from the home screen and from the Updates list.
inline constexpr std::size_t LAUNCHER_MAX_DESKTOP_APPS = 4096;

void launcher_append_desktop_apps(std::list<app> &apps);
