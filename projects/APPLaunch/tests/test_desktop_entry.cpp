/*
 * SPDX-FileCopyrightText: 2026 M5Stack Technology CO LTD
 *
 * SPDX-License-Identifier: MIT
 */

#include "desktop_entry.h"

#include <cassert>
#include <string>
#include <vector>

int main()
{
    const auto entry = parse_desktop_entry(
        "[Other]\nName=Ignored\n[Desktop Entry]\r\n"
        " Name = Demo App \r\nIcon = demo.png\n"
        "Exec=/usr/bin/demo --flag=value\nTerminal=True\nSysplause=0\n");
    assert(entry);
    assert(entry->name == "Demo App");
    assert(entry->icon == "demo.png");
    assert(entry->exec == "/usr/bin/demo --flag=value");
    assert(entry->terminal);
    assert(!entry->sysplause);
    assert(!parse_desktop_entry("[Desktop Entry]\nName=Missing Exec\n"));
    assert(!parse_desktop_entry("[Desktop Entry]\nExec=missing-name\n"));

    const auto defaults = parse_desktop_entry("[Desktop Entry]\nName=A\nExec=a\n");
    assert(defaults && !defaults->terminal && defaults->sysplause);
    assert(!defaults->desk_tile);

    const auto tile = parse_desktop_entry("[Desktop Entry]\nName=Buddy List\nExec=a --screen buddies\nX-Ground0-DeskTile=true\n");
    assert(tile && tile->desk_tile && tile->desk.empty());

    assert(desktop_entry_filename_valid("demo.desktop"));
    assert(!desktop_entry_filename_valid(".desktop"));
    assert(!desktop_entry_filename_valid("../demo.desktop"));
    assert(!desktop_entry_filename_valid("sub\\demo.desktop"));
    assert(!desktop_entry_filename_valid("bad\n.desktop"));

    assert(!parse_desktop_entry(
        "[Desktop Entry]\nType=Link\nName=A\nExec=python3\n"));
    assert(!parse_desktop_entry(
        "[Desktop Entry]\nHidden=true\nName=A\nExec=python3\n"));
    assert(!parse_desktop_entry(
        "[Desktop Entry]\nNoDisplay=1\nName=A\nExec=python3\n"));
    std::string nul_exec = "[Desktop Entry]\nName=A\nExec=python3";
    nul_exec.push_back('\0');
    nul_exec += " --unsafe\n";
    assert(!parse_desktop_entry(nul_exec));
    assert(!parse_desktop_entry("[Desktop Entry]\nName=Bad\tName\nExec=python3\n"));
    assert(!parse_desktop_entry(
        "[Desktop Entry]\nName=" +
        std::string(DESKTOP_ENTRY_MAX_NAME_BYTES + 1, 'a') + "\nExec=python3\n"));

    // Desktop Actions: only those named in Actions=, in that order, valid and
    // unique. X-Ground0-Desk keeps only ids that are actions.
    const auto suite = parse_desktop_entry(
        "[Desktop Entry]\nName=Suite\nExec=/usr/bin/suite\n"
        "Actions=b;a;missing;bad;a;noexec;\n"
        "X-Ground0-Desk=a;missing;b;a;\n"
        "[Desktop Action a]\nName=Alpha\nExec=/usr/bin/suite --screen a\nIcon=a.png\n"
        "[Desktop Action b]\nName=Beta\nExec=/usr/bin/suite --screen b\n"
        "[Desktop Action a]\nName=Second copy\nExec=/usr/bin/other\n"
        "[Desktop Action bad]\nName=Bad\tName\nExec=x\n"
        "[Desktop Action noexec]\nName=No Exec\n"
        "[Desktop Action ../x]\nName=Path\nExec=x\n"
        "[Desktop Action unlisted]\nName=Unlisted\nExec=x\n");
    assert(suite);
    assert(suite->exec == "/usr/bin/suite");   // action keys never leak into the entry
    assert(suite->actions.size() == 2);
    assert(suite->actions[0].id == "b" && suite->actions[0].name == "Beta" && suite->actions[0].icon.empty());
    assert(suite->actions[1].id == "a" && suite->actions[1].exec == "/usr/bin/suite --screen a");
    assert(suite->actions[1].icon == "a.png");
    assert((suite->desk == std::vector<std::string>{"a", "b"}));

    // A section before [Desktop Entry] still counts; no Actions= means none.
    const auto early = parse_desktop_entry(
        "[Desktop Action a]\nName=A\nExec=a\n[Desktop Entry]\nName=E\nExec=e\nActions=a\n");
    assert(early && early->actions.size() == 1 && early->name == "E" && early->exec == "e");
    const auto none = parse_desktop_entry(
        "[Desktop Entry]\nName=E\nExec=e\nX-Ground0-Desk=a\n[Desktop Action a]\nName=A\nExec=a\n");
    assert(none && none->actions.empty() && none->desk.empty());

    std::string many = "[Desktop Entry]\nName=M\nExec=m\nActions=";
    for (int i = 0; i < 20; ++i) many += "a" + std::to_string(i) + ";";
    many += "\n";
    for (int i = 0; i < 20; ++i)
        many += "[Desktop Action a" + std::to_string(i) + "]\nName=N\nExec=m " + std::to_string(i) + "\n";
    const auto capped = parse_desktop_entry(many);
    assert(capped && capped->actions.size() == DESKTOP_ENTRY_MAX_ACTIONS);
}
