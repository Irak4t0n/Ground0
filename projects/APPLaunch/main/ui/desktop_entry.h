/*
 * SPDX-FileCopyrightText: 2026 M5Stack Technology CO LTD
 *
 * SPDX-License-Identifier: MIT
 */
#pragma once

#include <optional>
#include <string>
#include <string_view>
#include <vector>

// A [Desktop Action <id>] section named in the entry's Actions= key: another
// way into the same app, such as one of its screens.
struct DesktopAction
{
    std::string id;
    std::string name;
    std::string icon;   // empty: use the app's icon
    std::string exec;
};

struct DesktopEntry
{
    std::string name;
    std::string icon;
    std::string exec;
    bool terminal = false;
    bool sysplause = true;
    std::vector<DesktopAction> actions;   // in Actions= order; each valid and unique
    // X-Ground0-Desk: the action ids the app offers as desktop tiles, in
    // order. Only ids that are also in `actions`.
    std::vector<std::string> desk;
    // X-Ground0-DeskTile=true: the app itself is a desktop tile, before any
    // action tiles.
    bool desk_tile = false;
};

inline constexpr std::size_t DESKTOP_ENTRY_MAX_NAME_BYTES = 128;
inline constexpr std::size_t DESKTOP_ENTRY_MAX_ICON_BYTES = 512;
inline constexpr std::size_t DESKTOP_ENTRY_MAX_EXEC_BYTES = 512;
inline constexpr std::size_t DESKTOP_ENTRY_MAX_ACTIONS = 16;
inline constexpr std::size_t DESKTOP_ENTRY_MAX_ACTION_ID_BYTES = 32;

std::optional<DesktopEntry> parse_desktop_entry(std::string_view contents);
bool desktop_entry_filename_valid(std::string_view name);
