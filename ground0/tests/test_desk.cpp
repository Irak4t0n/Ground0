// SPDX-FileCopyrightText: 2026 Irak4t0n
// SPDX-License-Identifier: MIT
// Tests for the desktop tiles, the F-key bar (ground0_desk.cpp) and theme stepping. Built and run by run.sh.
#include "ground0_desk.hpp"
#include "ground0_theme.hpp"

#include <cstdio>
#include <string>

namespace {
int checks = 0, fails = 0;

void is(const char *what, const std::string &got, const std::string &wanted)
{
    ++checks;
    if (got == wanted) return;
    ++fails;
    std::printf("FAIL %s: got '%s', wanted '%s'\n", what, got.c_str(), wanted.c_str());
}

std::string keys(const std::vector<ground0::DeskTile> &tiles)
{
    std::string out;
    for (const ground0::DeskTile &tile : tiles) out += (out.empty() ? "" : " ") + tile.key;
    return out;
}

std::string numbers(const std::vector<std::size_t> &values)
{
    std::string out;
    for (const std::size_t value : values) out += (out.empty() ? "" : " ") + std::to_string(value);
    return out;
}

ground0::DeskSource suite()
{
    ground0::DeskSource source;
    source.desktop_id = "1999online";
    source.icon = "/suite.png";
    source.actions = {{"buddies", "Buddy List", "/buddies.png"}, {"mailbox", "Mailbox", ""}, {"amp", "MeshAmp", ""}};
    source.desk = {"buddies", "mailbox"};   // amp is an action, not a tile
    return source;
}
} // namespace

int main()
{
    using namespace ground0;
    const std::string commands = "cmd:programs cmd:find cmd:updates cmd:panel cmd:skins";

    // No app offers tiles: the five commands.
    is("commands only", keys(desk_tiles({}, {})), commands);

    // A built-in (no desktop id) never gets tiles; the suite's come first, in its desk order.
    DeskSource builtin;
    builtin.actions = {{"x", "X", ""}};
    builtin.desk = {"x"};
    std::vector<DeskSource> sources = {builtin, suite()};
    std::vector<DeskTile> tiles = desk_tiles(sources, {});
    is("app tiles first", keys(tiles), "app:1999online:buddies app:1999online:mailbox " + commands);
    is("tile label", tiles[0].label, "Buddy List");
    is("own icon", tiles[0].icon, "/buddies.png");
    is("app icon when the action has none", tiles[1].icon, "/suite.png");
    is("source index", std::to_string(tiles[1].source), "1");
    is("action id", tiles[1].action, "mailbox");
    is("command flag", tiles[2].is_command ? "yes" : "no", "yes");

    // The same .desktop name twice: one set of tiles.
    sources.push_back(suite());
    is("duplicate app", keys(desk_tiles(sources, {})), "app:1999online:buddies app:1999online:mailbox " + commands);

    // Saved order first; unknown and repeated keys are skipped; the rest follow.
    tiles = desk_tiles({suite()}, {"cmd:skins", "app:gone:x", "app:1999online:mailbox", "cmd:skins"});
    is("saved order", keys(tiles),
       "cmd:skins app:1999online:mailbox app:1999online:buddies cmd:programs cmd:find cmd:updates cmd:panel");

    // An app that is itself a tile comes before its action tiles, with its own name and icon.
    {
        DeskSource whole = suite();
        whole.name = "1999 Online";
        whole.desk_tile = true;
        const std::vector<DeskTile> own = desk_tiles({whole}, {});
        is("app tile first", keys(own), "app:1999online app:1999online:buddies app:1999online:mailbox " + commands);
        is("app tile label", own[0].label, "1999 Online");
        is("app tile icon", own[0].icon, "/suite.png");
        is("app tile has no action", own[0].action, "");
        DeskSource buddies;
        buddies.desktop_id = "1999online-buddies";
        buddies.name = "Buddy List";
        buddies.desk_tile = true;
        const std::vector<DeskTile> two = desk_tiles({buddies}, {});
        is("bar takes a whole-app tile", two[desk_bar_entries(two)[0].tile].key, "app:1999online-buddies");
    }

    // F-key bar: five fit; more pages four at a time with the fifth key as More.
    is("five fit", numbers(bar_slots(5, 0)), "0 1 2 3 4");
    is("five: no more", bar_has_more(5) ? "yes" : "no", "no");
    is("one page", std::to_string(bar_pages(5)), "1");
    is("eight: page 0", numbers(bar_slots(8, 0)), "0 1 2 3");
    is("eight: page 1", numbers(bar_slots(8, 1)), "4 5 6 7");
    is("eight: wraps", numbers(bar_slots(8, 2)), "0 1 2 3");
    is("nine: last page short", numbers(bar_slots(9, 2)), "8");
    is("nine: pages", std::to_string(bar_pages(9)), "3");
    is("page of entry 6", std::to_string(bar_page_of(9, 6)), "1");
    is("page of entry 2 when all fit", std::to_string(bar_page_of(4, 2)), "0");
    is("empty bar", numbers(bar_slots(0, 0)), "");
    is("desktop bar size", std::to_string(desk_bar().size()), "8");

    // Desktop bar: the first two app tiles, then the commands.
    {
        const std::vector<DeskTile> desk = desk_tiles({suite()}, {});
        const std::vector<DeskBarEntry> bar = desk_bar_entries(desk);
        is("bar size with the suite", std::to_string(bar.size()), "10");
        is("bar starts with a tile", bar[0].is_tile ? desk[bar[0].tile].key : "cmd", "app:1999online:buddies");
        is("second tile", bar[1].is_tile ? desk[bar[1].tile].key : "cmd", "app:1999online:mailbox");
        is("then Find", bar[2].is_tile ? "tile" : desk_command_key(bar[2].command), "find");
        is("no apps: commands only", std::to_string(desk_bar_entries(desk_tiles({}, {})).size()), "8");
        const std::vector<DeskTile> moved = desk_tiles({suite()}, {"cmd:skins", "app:1999online:mailbox"});
        is("saved order picks the bar tiles", moved[desk_bar_entries(moved)[0].tile].key, "app:1999online:mailbox");
        is("bar word", bar_word("Buddy List"), "Buddy");
        is("bar word, one word", bar_word("Mailbox"), "Mailbox");
    }

    // Skins: the 1999 Online desktop steps through the retro skins only.
    const int w95 = theme_from_id("w95"), winamp = theme_from_id("winamp");
    const int chromeshore = theme_from_id("chromeshore");
    is("w95 is a skin", theme_at(w95).retro ? "yes" : "no", "yes");
    is("chromeshore is not", theme_at(chromeshore).retro ? "yes" : "no", "no");
    is("next skin after w95", theme_at(step_theme(w95, 1, true)).id, "me");
    is("skins wrap forward", theme_at(step_theme(winamp, 1, true)).id, "w95");
    is("skins wrap back", theme_at(step_theme(w95, -1, true)).id, "winamp");
    is("from an original to a skin", theme_at(step_theme(chromeshore, 1, true)).retro ? "yes" : "no", "yes");
    is("all themes without the brand", std::to_string(step_theme(w95, 1, false)), std::to_string((w95 + 1) % theme_count()));
    int skins = 0;
    for (int i = 0; i < theme_count(); ++i) skins += theme_at(i).retro ? 1 : 0;
    is("fourteen skins", std::to_string(skins), "14");

    std::printf("%d checks, %d failed\n", checks, fails);
    return fails == 0 ? 0 : 1;
}
