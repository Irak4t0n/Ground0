/* SPDX-License-Identifier: MIT
 * Upstream license: MIT, see LVGL-LICENSE.txt.
 *
 * Altered source version: this is NOT the original LVGL file.
 * APPLaunch local override of LVGL 9.5 (85aa60d) src/misc/lv_async.c.
 * Only change: lv_async_call() and lv_async_call_cancel() hold the LVGL lock.
 *
 * Why. The launcher's worker threads (the start-up sound, the sudo helper, the
 * SSH page) hand their results to the screen thread with lv_async_call(). LVGL
 * expects the caller of any lv_ function on another thread to hold lv_lock(),
 * and they did not. lv_async_call() creates its timer, which wakes the screen
 * thread, before it fills in the callback, so the screen thread could run the
 * timer while the callback was still whatever the allocator had left in that
 * memory: a jump to a bad address, roughly one start in twenty on a Cardputer
 * Zero, two seconds after start when the start-up sound finished. The lock is
 * the one lv_timer_handler() holds while it runs timers, and it is re-entrant,
 * so calling this from the screen thread is unchanged.
 */
/**
 * @file lv_async.c
 *
 */

/*********************
 *      INCLUDES
 *********************/

/* Paths as the other local overrides use them (relative to an LVGL library folder). */
#include "../../misc/lv_async.h"
#include "../../misc/lv_timer_private.h"
#include "../../stdlib/lv_mem.h"
#include "../../osal/lv_os.h"

/*********************
 *      DEFINES
 *********************/

/**********************
 *      TYPEDEFS
 **********************/

typedef struct _lv_async_info_t {
    lv_async_cb_t cb;
    void * user_data;
} lv_async_info_t;

/**********************
 *  STATIC PROTOTYPES
 **********************/

static void lv_async_timer_cb(lv_timer_t * timer);

/**********************
 *  STATIC VARIABLES
 **********************/

/**********************
 *      MACROS
 **********************/

/**********************
 *   GLOBAL FUNCTIONS
 **********************/

lv_result_t lv_async_call(lv_async_cb_t async_xcb, void * user_data)
{
    /*Allocate an info structure, filled in before any timer can see it*/
    lv_async_info_t * info = lv_malloc(sizeof(lv_async_info_t));

    if(info == NULL)
        return LV_RESULT_INVALID;

    info->cb = async_xcb;
    info->user_data = user_data;

    /*Create a new timer, under the lock the timer handler runs under*/
    lv_lock();
    lv_timer_t * timer = lv_timer_create(lv_async_timer_cb, 0, info);

    if(timer == NULL) {
        lv_unlock();
        lv_free(info);
        return LV_RESULT_INVALID;
    }

    lv_timer_set_repeat_count(timer, 1);
    lv_unlock();
    return LV_RESULT_OK;
}

lv_result_t lv_async_call_cancel(lv_async_cb_t async_xcb, void * user_data)
{
    lv_lock();
    lv_timer_t * timer = lv_timer_get_next(NULL);
    lv_result_t res = LV_RESULT_INVALID;

    while(timer != NULL) {
        /*Find the next timer node*/
        lv_timer_t * timer_next = lv_timer_get_next(timer);

        /*Find async timer callback*/
        if(timer->timer_cb == lv_async_timer_cb) {
            lv_async_info_t * info = (lv_async_info_t *)timer->user_data;

            /*Match user function callback and user data*/
            if(info->cb == async_xcb && info->user_data == user_data) {
                lv_timer_delete(timer);
                lv_free(info);
                res = LV_RESULT_OK;
            }
        }

        timer = timer_next;
    }

    lv_unlock();
    return res;
}

/**********************
 *   STATIC FUNCTIONS
 **********************/

static void lv_async_timer_cb(lv_timer_t * timer)
{
    /*Save the info because an lv_async_call_cancel might delete it in the callback*/
    lv_async_info_t * info = (lv_async_info_t *)timer->user_data;
    lv_async_info_t info_save = *info;
    lv_timer_delete(timer);
    lv_free(info);

    info_save.cb(info_save.user_data);
}
