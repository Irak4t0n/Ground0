/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: MIT
 */

// Desktop home: which tiles it shows and what the F-key bar holds. Plain
// data, no LVGL, so it is tested on its own (ground0/tests/test_desk.cpp).
#pragma once

#include <cstddef>
#include <string>
#include <vector>

namespace ground0 {

// One Desktop Action of an installed app (see desktop_entry.h).
struct DeskSourceAction
{
    std::string id;
    std::string name;
    std::string icon;   // empty: the app's own icon
};

// One app as the desktop sees it.
struct DeskSource
{
    std::string desktop_id;   // .desktop file name without the suffix; empty for built-ins
    std::string name;
    std::string icon;
    bool desk_tile = false;   // X-Ground0-DeskTile: the app itself is a tile
    std::vector<DeskSourceAction> actions;
    std::vector<std::string> desk;   // action ids the app offers as tiles, in order
};

enum class DeskCommand { Programs, Find, Updates, Panel, Skins, Radio, Hdmi, Wifi };

struct DeskTile
{
    // Stable name: "app:<desktop id>:<action id>", "app:<desktop id>" for the
    // app itself, or "cmd:<command>". Saved
    // in the settings key `desk`, so it must not depend on the app order.
    std::string key;
    std::string label;
    std::string icon;          // app tiles; empty for commands
    bool is_command = false;
    DeskCommand command = DeskCommand::Programs;
    std::size_t source = 0;    // app tiles: index into the sources
    std::string action;        // app tiles: the action id; empty for the app itself
};

const char *desk_command_key(DeskCommand command);   // "programs", "find", ...
const char *desk_command_label(DeskCommand command); // "Programs", "Find", ...

// App tiles (sources in order; per app, the app itself if it asks, then its
// actions in desk order), then Programs, Find,
// Updates, Control Panel and Skins. `order` (the settings key `desk`) lists
// tile keys to show first, in that order; keys of tiles that do not exist
// are skipped, and tiles it does not name follow in the default order, so a
// newly installed app still shows up.
std::vector<DeskTile> desk_tiles(const std::vector<DeskSource> &sources,
                                 const std::vector<std::string> &order);

// The F-key bar on the desktop, in order.
std::vector<DeskCommand> desk_bar();

// One desktop bar entry: an app tile or a command.
struct DeskBarEntry
{
    bool is_tile = false;
    std::size_t tile = 0;                          // index into the tiles
    DeskCommand command = DeskCommand::Programs;
};
// The first kBarAppTiles app tiles (in tile order, so the saved `desk` order
// picks them), then desk_bar().
constexpr std::size_t kBarAppTiles = 2;
std::vector<DeskBarEntry> desk_bar_entries(const std::vector<DeskTile> &tiles);
// A short bar label for a tile: its first word ("Buddy List" -> "Buddy").
std::string bar_word(const std::string &label);

// The bar has five F-keys. Up to five entries fit on one page; with more,
// each page holds four and the fifth key is "More", which shows the next page.
constexpr std::size_t kBarKeys = 5;
std::size_t bar_pages(std::size_t entries);
// Entry indexes on the bar keys (F4..) for `page` (taken modulo the page count). Shorter
// than the key count on the last page.
std::vector<std::size_t> bar_slots(std::size_t entries, std::size_t page);
// True when the fifth key is "More" on every page.
bool bar_has_more(std::size_t entries);
// The page that shows entry `entry`.
std::size_t bar_page_of(std::size_t entries, std::size_t entry);

} // namespace ground0
