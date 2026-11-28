/*
 * SPDX-FileCopyrightText: 2026 M5Stack Technology CO LTD
 *
 * SPDX-License-Identifier: MIT
 */

#include "launch.h"

#include <utility>

app::app(std::string name, std::string icon, std::string exec, bool terminal)
    : Name(std::move(name)), Icon(std::move(icon)), Exec(exec)
{
    launch_exec = [terminal](Launch *owner, const std::string &line) {
        if (!owner || line.empty()) return;
        if (terminal) owner->launch_Exec_in_terminal(line);
        else owner->launch_Exec(line);
    };
    launch = [exec = std::move(exec), run = launch_exec](Launch *owner) { run(owner, exec); };
}

app::app(std::string name, std::string icon, std::string exec, bool terminal, bool sysplause)
    : Name(std::move(name)), Icon(std::move(icon)), Exec(exec)
{
    launch_exec = [terminal, sysplause](Launch *owner, const std::string &line) {
        if (!owner || line.empty()) return;
        if (terminal) owner->launch_Exec_in_terminal(line, sysplause);
        else owner->launch_Exec(line);
    };
    launch = [exec = std::move(exec), run = launch_exec](Launch *owner) { run(owner, exec); };
}

app::app(std::string name,
         std::string icon,
         std::string exec,
         bool terminal,
         bool sysplause,
         bool run_as_root)
    : Name(std::move(name)), Icon(std::move(icon)), Exec(exec)
{
    launch_exec = [terminal, sysplause, run_as_root](Launch *owner, const std::string &line) {
        if (!owner || line.empty()) return;
        if (terminal) owner->launch_Exec_in_terminal(line, sysplause);
        else owner->launch_Exec(line, run_as_root);
    };
    launch = [exec = std::move(exec), run = launch_exec](Launch *owner) { run(owner, exec); };
}

app::app(std::string name,
         std::string icon,
         std::string exec,
         bool terminal,
         bool sysplause,
         bool run_as_root,
         TerminalHelpFactory help_factory)
    : Name(std::move(name)), Icon(std::move(icon)), Exec(exec)
{
    launch_exec = [terminal, sysplause, run_as_root, help_factory](Launch *owner,
                                                                   const std::string &line) {
        if (!owner || line.empty()) return;
        if (terminal) owner->launch_Exec_in_terminal(line, sysplause, help_factory);
        else owner->launch_Exec(line, run_as_root);
    };
    launch = [exec = std::move(exec), run = launch_exec](Launch *owner) { run(owner, exec); };
}
