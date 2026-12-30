#!/bin/sh
# SPDX-License-Identifier: MIT
# The fixes Ground0 carries inside the stock launcher's own files. A merge of a new
# stock version can drop one without any conflict; this says so before a release does.
#   sh ground0/tests/test-patches.sh
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
checks=0; fails=0
check() {   # check <what> <command...>
    what=$1; shift; checks=$((checks + 1))
    "$@" || { fails=$((fails + 1)); echo "FAIL: $what"; }
}
between() { # between <file> <from> <to> <text>: text appears between the two lines
    sed -n "/$2/,/$3/p" "$1" | grep -qF -- "$4"
}

ROLLER="$ROOT/projects/APPLaunch/main/ui/settings/settings_menu_roller.hpp"
for call in "lv_anim_delete(object, nullptr)" "lv_obj_remove_event_cb_with_user_data(ComponensObj, scroll_event_cb, this)" "lv_group_remove_obj(ComponensObj)"; do
    check "Settings: the list is cut loose from its roller when Settings closes ($call)" \
        between "$ROLLER" "~LvSettingRoller() override" "void AnimateNextIn" "$call"
done

LOADING="$ROOT/projects/APPLaunch/main/ui/ui_loading.cpp"
check "Loading overlay: its spinner stops turning when the overlay is hidden" \
    between "$LOADING" "^void hide()" "^}" "spinner_rest();"
check "Loading overlay: and turns again when it is shown" \
    between "$LOADING" "^void show(" "^}" "spinner_spin();"

POLICY="$ROOT/ext_components/cp0_lvgl/src/cp0/cp0_desktop_exec_policy.cpp"
check "launcher entries: a program named without its folder is accepted when it is installed" \
    grep -q "if (allowed || installed_program(token)) return Result{true, {}};" "$POLICY"

SOUND="$ROOT/ext_components/cp0_lvgl/src/cp0/cp0_audio_system_sound_player.cpp"
last_member() { [ "$(sed -n '/std::thread worker_;/,/^};/p' "$SOUND" | grep -c ';')" = 2 ]; }
check "system sounds: the worker thread is the last member, so it starts after the others exist" last_member

check "lv_async_call takes the LVGL lock (Ground0's own lv_async.c is built)" \
    grep -q "lv_lock" "$ROOT/projects/APPLaunch/main/lvgl/lv_async.c"
check "out of memory: the home screen is the last of the user's programs to be stopped" \
    grep -qx "OOMScoreAdjust=100" "$ROOT/ground0/packaging/files/10-ground0.conf"
check "updates: an updater that is no longer running is noticed, not waited for" \
    grep -q "updater_gone(cache_path(\"update.pid\"))" "$ROOT/projects/APPLaunch/main/ui/ground0_home.cpp"

[ "$fails" = 0 ] || { echo "patches: $fails of $checks checks FAILED"; exit 1; }
echo "patches: $checks checks passed"
