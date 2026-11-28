/*
 * SPDX-FileCopyrightText: 2026 M5Stack Technology CO LTD
 *
 * SPDX-License-Identifier: MIT
 */
#include "desktop_entry.h"

#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace {
void trim(std::string &value)
{
    const size_t first = value.find_first_not_of(" \t");
    if (first == std::string::npos) {
        value.clear();
        return;
    }
    const size_t last = value.find_last_not_of(" \t");
    value = value.substr(first, last - first + 1);
}

bool parse_bool(const std::string &value)
{
    return value == "true" || value == "True" || value == "1";
}

bool contains_nul(const std::string &value)
{
    return value.find('\0') != std::string::npos;
}

bool contains_control(const std::string &value)
{
    for (const unsigned char character : value) {
        if (character < 0x20 || character == 0x7F) return true;
    }
    return false;
}
// Action ids are plain words: letters, digits, '-' and '_'.
bool action_id_valid(const std::string &id)
{
    if (id.empty() || id.size() > DESKTOP_ENTRY_MAX_ACTION_ID_BYTES) return false;
    for (const unsigned char character : id) {
        const bool word = (character >= 'a' && character <= 'z') ||
                          (character >= 'A' && character <= 'Z') ||
                          (character >= '0' && character <= '9') ||
                          character == '-' || character == '_';
        if (!word) return false;
    }
    return true;
}

// "a;b;;c;" -> {"a", "b", "c"}
std::vector<std::string> split_list(const std::string &value)
{
    std::vector<std::string> items;
    std::string item;
    std::istringstream stream(value);
    while (std::getline(stream, item, ';')) {
        trim(item);
        if (!item.empty()) items.push_back(item);
    }
    return items;
}

bool action_valid(const DesktopAction &action)
{
    return !action.name.empty() && !action.exec.empty() &&
           action.name.size() <= DESKTOP_ENTRY_MAX_NAME_BYTES &&
           action.icon.size() <= DESKTOP_ENTRY_MAX_ICON_BYTES &&
           action.exec.size() <= DESKTOP_ENTRY_MAX_EXEC_BYTES &&
           !contains_control(action.name) && !contains_control(action.icon) &&
           !contains_control(action.exec);
}
} // namespace

bool desktop_entry_filename_valid(std::string_view name)
{
    constexpr std::string_view suffix = ".desktop";
    if (name.size() <= suffix.size() ||
        name.substr(name.size() - suffix.size()) != suffix)
        return false;
    for (const unsigned char character : name) {
        if (character < 0x20 || character == 0x7F || character == '/' || character == '\\')
            return false;
    }
    return true;
}

std::optional<DesktopEntry> parse_desktop_entry(std::string_view contents)
{
    DesktopEntry entry;
    bool in_desktop_entry = false;
    std::string action_names;      // Actions=
    std::string desk_names;        // X-Ground0-Desk=
    std::unordered_map<std::string, DesktopAction> sections;
    DesktopAction *section = nullptr;   // the [Desktop Action ...] being read
    bool hidden = false;
    bool valid_type = true;
    std::istringstream stream{std::string(contents)};
    std::string line;
    while (std::getline(stream, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.empty() || line[0] == '#' || line[0] == ';') continue;
        if (line[0] == '[') {
            in_desktop_entry = line == "[Desktop Entry]";
            section = nullptr;
            constexpr std::string_view prefix = "[Desktop Action ";
            if (line.size() > prefix.size() + 1 && line.compare(0, prefix.size(), prefix) == 0 &&
                line.back() == ']') {
                const std::string id = line.substr(prefix.size(), line.size() - prefix.size() - 1);
                // A repeated section is ignored rather than merged.
                if (action_id_valid(id) && sections.find(id) == sections.end()) {
                    section = &sections[id];
                    section->id = id;
                }
            }
            continue;
        }
        if (section) {
            const size_t separator = line.find('=');
            if (separator == std::string::npos) continue;
            std::string key = line.substr(0, separator);
            std::string value = line.substr(separator + 1);
            trim(key);
            trim(value);
            if (key == "Name") section->name = std::move(value);
            else if (key == "Icon") section->icon = std::move(value);
            else if (key == "Exec") section->exec = std::move(value);
            continue;
        }
        if (!in_desktop_entry) continue;

        const size_t separator = line.find('=');
        if (separator == std::string::npos) continue;
        std::string key = line.substr(0, separator);
        std::string value = line.substr(separator + 1);
        trim(key);
        trim(value);

        if (key == "Name") entry.name = std::move(value);
        else if (key == "Icon") entry.icon = std::move(value);
        else if (key == "Exec") entry.exec = std::move(value);
        else if (key == "Terminal") entry.terminal = parse_bool(value);
        else if (key == "Sysplause") entry.sysplause = parse_bool(value);
        else if (key == "Hidden" || key == "NoDisplay") hidden = hidden || parse_bool(value);
        else if (key == "Type") valid_type = value == "Application";
        else if (key == "Actions") action_names = std::move(value);
        else if (key == "X-Ground0-Desk") desk_names = std::move(value);
        else if (key == "X-Ground0-DeskTile") entry.desk_tile = parse_bool(value);
    }
    if (hidden || !valid_type || entry.name.empty() || entry.exec.empty() ||
        entry.name.size() > DESKTOP_ENTRY_MAX_NAME_BYTES ||
        entry.icon.size() > DESKTOP_ENTRY_MAX_ICON_BYTES ||
        entry.exec.size() > DESKTOP_ENTRY_MAX_EXEC_BYTES ||
        contains_control(entry.name) || contains_control(entry.icon) || contains_nul(entry.exec))
        return std::nullopt;

    // Only actions named in Actions=, in that order; a bad one is left out and
    // the rest of the app still loads.
    std::unordered_set<std::string> seen;
    for (const std::string &id : split_list(action_names)) {
        if (entry.actions.size() >= DESKTOP_ENTRY_MAX_ACTIONS) break;
        const auto found = sections.find(id);
        if (found == sections.end() || !action_valid(found->second) || !seen.insert(id).second)
            continue;
        entry.actions.push_back(found->second);
    }
    std::unordered_set<std::string> on_desk;
    for (const std::string &id : split_list(desk_names)) {
        if (seen.count(id) && on_desk.insert(id).second) entry.desk.push_back(id);
    }
    return entry;
}
