/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: MIT
 */

#include "ground0_desk.hpp"

#include <unordered_map>
#include <unordered_set>

namespace ground0 {

namespace {

constexpr DeskCommand kDeskCommands[] = {DeskCommand::Programs, DeskCommand::Find, DeskCommand::Updates,
                                         DeskCommand::Panel, DeskCommand::Skins};

} // namespace

const char *desk_command_key(DeskCommand command)
{
    switch (command) {
    case DeskCommand::Programs: return "programs";
    case DeskCommand::Find: return "find";
    case DeskCommand::Updates: return "updates";
    case DeskCommand::Panel: return "panel";
    case DeskCommand::Skins: return "skins";
    case DeskCommand::Radio: return "radio";
    case DeskCommand::Hdmi: return "hdmi";
    case DeskCommand::Wifi: return "wifi";
    }
    return "";
}

const char *desk_command_label(DeskCommand command)
{
    switch (command) {
    case DeskCommand::Programs: return "Programs";
    case DeskCommand::Find: return "Find";
    case DeskCommand::Updates: return "Updates";
    case DeskCommand::Panel: return "Control Panel";
    case DeskCommand::Skins: return "Skins";
    case DeskCommand::Radio: return "Radio";
    case DeskCommand::Hdmi: return "HDMI";
    case DeskCommand::Wifi: return "Wi-Fi";
    }
    return "";
}

std::vector<DeskTile> desk_tiles(const std::vector<DeskSource> &sources, const std::vector<std::string> &order)
{
    std::vector<DeskTile> all;
    std::unordered_set<std::string> keys;
    for (std::size_t i = 0; i < sources.size(); ++i) {
        const DeskSource &source = sources[i];
        if (source.desktop_id.empty()) continue;
        if (source.desk_tile && keys.insert("app:" + source.desktop_id).second) {
            DeskTile tile;
            tile.key = "app:" + source.desktop_id;
            tile.label = source.name;
            tile.icon = source.icon;
            tile.source = i;
            all.push_back(std::move(tile));
        }
        for (const std::string &id : source.desk) {
            for (const DeskSourceAction &action : source.actions) {
                if (action.id != id) continue;
                DeskTile tile;
                tile.key = "app:" + source.desktop_id + ":" + action.id;
                // Two .desktop files with one name: the first one wins.
                if (!keys.insert(tile.key).second) break;
                tile.label = action.name;
                tile.icon = action.icon.empty() ? source.icon : action.icon;
                tile.source = i;
                tile.action = action.id;
                all.push_back(std::move(tile));
                break;
            }
        }
    }
    for (const DeskCommand command : kDeskCommands) {
        DeskTile tile;
        tile.key = std::string("cmd:") + desk_command_key(command);
        tile.label = desk_command_label(command);
        tile.is_command = true;
        tile.command = command;
        all.push_back(std::move(tile));
    }
    if (order.empty()) return all;

    std::unordered_map<std::string, std::size_t> where;
    for (std::size_t i = 0; i < all.size(); ++i) where.emplace(all[i].key, i);
    std::vector<bool> taken(all.size(), false);
    std::vector<DeskTile> tiles;
    tiles.reserve(all.size());
    for (const std::string &key : order) {
        const auto found = where.find(key);
        if (found == where.end() || taken[found->second]) continue;
        taken[found->second] = true;
        tiles.push_back(all[found->second]);
    }
    for (std::size_t i = 0; i < all.size(); ++i)
        if (!taken[i]) tiles.push_back(std::move(all[i]));
    return tiles;
}

std::vector<DeskCommand> desk_bar()
{
    return {DeskCommand::Find,  DeskCommand::Programs, DeskCommand::Panel, DeskCommand::Skins,
            DeskCommand::Radio, DeskCommand::Updates,  DeskCommand::Hdmi,  DeskCommand::Wifi};
}

std::vector<DeskBarEntry> desk_bar_entries(const std::vector<DeskTile> &tiles)
{
    std::vector<DeskBarEntry> entries;
    for (std::size_t i = 0; i < tiles.size() && entries.size() < kBarAppTiles; ++i) {
        if (tiles[i].is_command) continue;
        DeskBarEntry entry;
        entry.is_tile = true;
        entry.tile = i;
        entries.push_back(entry);
    }
    for (const DeskCommand command : desk_bar()) {
        DeskBarEntry entry;
        entry.command = command;
        entries.push_back(entry);
    }
    return entries;
}

std::string bar_word(const std::string &label)
{
    const std::size_t space = label.find(' ');
    return space == std::string::npos ? label : label.substr(0, space);
}

bool bar_has_more(std::size_t entries)
{
    return entries > kBarKeys;
}

std::size_t bar_pages(std::size_t entries)
{
    if (!bar_has_more(entries)) return 1;
    const std::size_t per_page = kBarKeys - 1;
    return (entries + per_page - 1) / per_page;
}

std::vector<std::size_t> bar_slots(std::size_t entries, std::size_t page)
{
    const std::size_t per_page = bar_has_more(entries) ? kBarKeys - 1 : kBarKeys;
    const std::size_t first = (page % bar_pages(entries)) * per_page;
    std::vector<std::size_t> slots;
    for (std::size_t i = first; i < entries && slots.size() < per_page; ++i) slots.push_back(i);
    return slots;
}

std::size_t bar_page_of(std::size_t entries, std::size_t entry)
{
    if (!bar_has_more(entries) || entry >= entries) return 0;
    return entry / (kBarKeys - 1);
}

} // namespace ground0
