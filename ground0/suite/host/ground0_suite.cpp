/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

// Host for 1999 Online inside the launcher. It replaces the app's own
// start-up (src/core/application.cpp, src/app, src/platform/linux_input.cpp):
// the launcher already owns the display and the keyboard, so this file only
// gives the app's Router an LVGL screen to draw on and hands it the keys.
#include "ground0_suite.h"

#include "audio_player.h"
#include "game_state.h"
#include "linux_input.h"      // key numbers only; the reader itself is not compiled in
#include "logger.h"
#include "mesh_backend.h"
#include "lv_sprites.h"
#include "mm_sprites.h"
#include "router.h"
#include "screens.h"
#include "settings.h"
#include "skin.h"
#include "style.h"
#include "theme.h"

#include "lvgl.h"

#include <linux/input-event-codes.h>

#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>

namespace ground0::suite {
namespace {

struct Host
{
    std::unique_ptr<mm::GameState> game;
    std::unique_ptr<mm::ui::Router> router;
    lv_obj_t *screen = nullptr;        // 1999 Online draws here
    lv_obj_t *launcher = nullptr;      // the launcher's screen, shown again on close
    lv_theme_t *launcher_theme = nullptr;
    lv_timer_t *watch = nullptr;
    bool started = false;              // one-time start-up done
    bool mesh_started = false;
    bool closed = false;               // set on close, cleared by take_closed()
};

// Never destroyed: at process exit LVGL is already gone, and a Router that is
// still open must not be torn down into it.
Host &host()
{
    static Host *h = new Host;
    return *h;
}

bool screen_from_slug(const std::string &slug, mm::ui::ScreenId &out)
{
    for (int i = 0; i < static_cast<int>(mm::ui::ScreenId::Count); ++i) {
        const auto id = static_cast<mm::ui::ScreenId>(i);
        if (slug == mm::ui::screen_slug(id)) {
            out = id;
            return true;
        }
    }
    return false;
}

// What application.cpp does once per run, minus the display and the keyboard.
void start_once()
{
    Host &h = host();
    if (h.started) return;
    h.started = true;
    logger::Logger::init();
    logger::Logger::set_tag("1999online");
    mm::sprites::SpriteSet set = mm::sprites::SpriteSet::Gen2;
    const std::string saved = mm::settings().get_string("ui.sprites");
    if (!mm::sprites::parse_set(std::getenv("PC1999_SPRITES"), set))
        mm::sprites::parse_set(saved.c_str(), set);
    mm::sprites::set_active_set(set);
    mm::sprites::clear_cache();
    h.game = std::make_unique<mm::GameState>(mm::GameState::Options{});
    const char *assets = std::getenv("GROUND0_SUITE_ASSETS");
    mm::ui::fonts_init(assets && *assets ? assets : "/usr/share/1999online");
}

void leave()
{
    Host &h = host();
    if (!h.router) return;
    mm::settings().flush();
    h.router.reset();                               // its timer and screens go with it
    if (h.watch) {
        lv_timer_delete(h.watch);
        h.watch = nullptr;
    }
    lv_display_t *display = lv_display_get_default();
    if (h.launcher_theme) lv_display_set_theme(display, h.launcher_theme);
    if (h.launcher && lv_obj_is_valid(h.launcher)) lv_screen_load(h.launcher);
    if (h.screen) {
        lv_obj_delete(h.screen);                    // after the launcher's screen is active again
        h.screen = nullptr;
    }
    h.launcher = nullptr;
    h.closed = true;
}

void on_watch(lv_timer_t *) noexcept
{
    Host &h = host();
    if (h.router && h.router->quit_requested()) leave();
}

// Linux key code (+ the character it types) -> the raw key the Router reads.
uint32_t raw_key(uint32_t code, uint32_t codepoint)
{
    switch (code) {
    case KEY_ESC: return LV_KEY_ESC;
    case KEY_LEFT: return LV_KEY_LEFT;
    case KEY_RIGHT: return LV_KEY_RIGHT;
    case KEY_UP: return LV_KEY_UP;
    case KEY_DOWN: return LV_KEY_DOWN;
    case KEY_ENTER:
    case KEY_KPENTER: return LV_KEY_ENTER;
    case KEY_BACKSPACE: return LV_KEY_BACKSPACE;
    case KEY_DELETE: return LV_KEY_DEL;
    case KEY_TAB: return LV_KEY_NEXT;
    case KEY_SPACE: return ' ';
    case KEY_VOLUMEUP: return platform::kKeyVolumeUp;
    case KEY_VOLUMEDOWN: return platform::kKeyVolumeDown;
    case KEY_MUTE: return platform::kKeyMute;
    case KEY_PLAYPAUSE: return platform::kKeyPlayPause;
    case KEY_PREVIOUSSONG: return platform::kKeyPrevSong;
    case KEY_NEXTSONG: return platform::kKeyNextSong;
    default: break;
    }
    if (code >= KEY_F1 && code <= KEY_F10) return platform::kKeyF1 + (code - KEY_F1);
    return codepoint >= 32 && codepoint < 127 ? codepoint : 0;
}

} // namespace

bool built_in() { return true; }

const char *slug_for_exec(const char *exec)
{
    static std::string slug;
    if (!exec) return nullptr;
    const std::string line(exec);
    // The program is the first word; only 1999 Online's own binary counts.
    const std::string program = line.substr(0, line.find(' '));
    const std::size_t slash = program.rfind('/');
    if ((slash == std::string::npos ? program : program.substr(slash + 1)) != "1999online") return nullptr;
    slug.clear();
    const std::size_t at = line.find("--screen ");
    if (at != std::string::npos) {
        const std::size_t from = at + 9;
        slug = line.substr(from, line.find(' ', from) - from);
    }
    return slug.c_str();
}

bool open(const char *slug, const char *skin)
{
    Host &h = host();
    if (h.router) return true;
    lv_display_t *display = lv_display_get_default();
    if (!display) return false;
    start_once();

    h.launcher = lv_screen_active();
    h.launcher_theme = lv_display_get_theme(display);
    h.screen = lv_obj_create(nullptr);
    lv_screen_load(h.screen);
    // 1999 Online styles its widgets through its own LVGL theme. The
    // launcher's theme is put back on close, so launcher objects keep theirs.
    view::apply_lvgl_theme(display, true, mm::ui::font_body());
    int index = skin && *skin ? mm::ui::skin_from_id(skin) : -1;
    if (index < 0) {
        const std::string saved = mm::settings().get_string("ui.skin");
        index = saved.empty() ? -1 : mm::ui::skin_from_id(saved.c_str());
    }
    mm::ui::set_skin(index >= 0 ? index : 0);

    h.router = std::make_unique<mm::ui::Router>(*h.game);
    h.router->start();
    mm::ui::ScreenId start{};
    if (slug && *slug && screen_from_slug(slug, start) && start != mm::ui::ScreenId::Menu) {
        h.router->push(start);
        h.router->set_exit_on_root(true);
    }
    if (!h.mesh_started) {
        h.mesh_started = true;
        mm::MeshBackend::Options options;
        const char *demo = std::getenv("GROUND0_SUITE_DEMO");
        options.demo = demo && *demo == '1';
        mm::mesh_backend().start(options);
    }
    h.watch = lv_timer_create(on_watch, 50, nullptr);
    h.closed = false;
    return true;
}

bool active() { return host().router != nullptr; }

void key(uint32_t key_code, uint32_t codepoint, int state)
{
    Host &h = host();
    if (!h.router) return;
    const uint32_t raw = raw_key(key_code, codepoint);
    if (!raw) return;
    if (state == 0) {
        h.router->handle_raw_release(raw);
        return;
    }
    if (state != 1) return;                         // the Router repeats held directions itself
    if (raw == platform::kKeyVolumeUp || raw == platform::kKeyVolumeDown || raw == platform::kKeyMute) {
        mm::AudioPlayer &player = mm::audio_player();
        if (raw == platform::kKeyMute) player.toggle_mute();
        else player.set_volume(player.volume() + (raw == platform::kKeyVolumeUp ? 5 : -5));
        mm::settings().set_int("amp.volume", player.volume());
        return;
    }
    // On the app's own menu the first Esc arms "hold to exit"; in the launcher
    // there is nothing behind the menu, so a second Esc there closes it.
    const bool on_menu = h.router->top_id() == mm::ui::ScreenId::Menu;
    h.router->handle_raw_key(raw, false);
    if (on_menu && raw == LV_KEY_ESC && h.router && h.router->top_id() == mm::ui::ScreenId::Menu) leave();
}

bool take_closed()
{
    Host &h = host();
    const bool was = h.closed;
    h.closed = false;
    return was;
}

void close() { leave(); }

} // namespace ground0::suite
