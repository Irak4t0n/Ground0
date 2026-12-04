/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: MIT
 *
 * What LVGL does when one of its own checks fails (out of memory, a null
 * object). Its default is to spin forever, which leaves the screen frozen
 * until the power is cut. Ending the program instead lets the service start
 * the launcher again within seconds, and the crash recorder notes where.
 *
 * Put in front of every LVGL source file by main/SConstruct; the assembly
 * files among them have no use for it.
 */
#if !defined(GROUND0_LV_ASSERT_H) && !defined(__ASSEMBLER__)
#define GROUND0_LV_ASSERT_H

#include <stdlib.h>

#define LV_ASSERT_HANDLER abort();

#endif
