/*
 * SPDX-FileCopyrightText: 2026 M5Stack Technology CO LTD
 *
 * SPDX-License-Identifier: MIT
 */

#pragma once
#ifndef LV_COLOR_16_SWAP
#define LV_COLOR_16_SWAP 0
#endif

// Stub freetype API when disabled (Emscripten build)
#if defined(LV_USE_FREETYPE) && LV_USE_FREETYPE == 0
#ifndef LV_FREETYPE_FONT_RENDER_MODE_BITMAP
#define LV_FREETYPE_FONT_RENDER_MODE_BITMAP 0
#define LV_FREETYPE_FONT_RENDER_MODE_BITMAP_MONO 2
#define LV_FREETYPE_FONT_STYLE_NORMAL 0
#define LV_FREETYPE_FONT_STYLE_BOLD   1
#include "lvgl/lvgl.h"
typedef int lv_freetype_font_style_t;
typedef int lv_freetype_font_render_mode_t;
static inline lv_font_t *lv_freetype_font_create(const char *path, lv_freetype_font_render_mode_t mode,
                                                 int size, lv_freetype_font_style_t style)
{ (void)path; (void)mode; (void)size; (void)style; return NULL; }
static inline void lv_freetype_font_delete(lv_font_t *font)
{ (void)font; }
#endif
#endif

// macOS has no execvpe or struct stat::st_mtim and declares environ nowhere;
// the launcher (ground0_system.cpp) uses all three.
#if defined(__APPLE__)
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
extern char **environ;
#define st_mtim st_mtimespec
static inline int execvpe(const char *file, char *const argv[], char *const envp[])
{
    environ = (char **)envp;   // only called in a forked child, just before exec
    return execvp(file, argv);
}
// The SDK may declare pipe2, but the dylib is linked with dynamic_lookup and
// it resolves to null at run time on some releases: use our own.
static inline int emu_pipe2(int fds[2], int flags)
{
    if (pipe(fds) != 0) return -1;
    for (int i = 0; i < 2; ++i) {
        if (flags & O_CLOEXEC) fcntl(fds[i], F_SETFD, FD_CLOEXEC);
        if (flags & O_NONBLOCK) fcntl(fds[i], F_SETFL, fcntl(fds[i], F_GETFL) | O_NONBLOCK);
    }
    return 0;
}
#define pipe2 emu_pipe2
#endif
