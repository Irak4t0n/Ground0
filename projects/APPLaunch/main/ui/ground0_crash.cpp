/*
 * SPDX-FileCopyrightText: 2026 Irak4t0n
 *
 * SPDX-License-Identifier: MIT
 */
#include "ground0_crash.hpp"

#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>

#include <execinfo.h>
#include <fcntl.h>
#include <link.h>
#include <sys/stat.h>
#include <ucontext.h>
#include <unistd.h>

namespace {

char g_log[300];            // where the note goes; filled in before any handler can run
char g_stack[64 * 1024];    // the handler's own stack, so a stack overflow can be noted too
char g_build[2 * 20 + 1] = "unknown";   // which build this is, as `readelf -n` prints it

// The linker stamps every build with an ID of its own. It is looked up once at
// start, so a note says exactly which program crashed: the addresses in it mean
// something only next to that same build.
int find_build_id(dl_phdr_info *object, size_t, void *)
{
    for (int i = 0; i < object->dlpi_phnum; ++i) {
        const ElfW(Phdr) &segment = object->dlpi_phdr[i];
        if (segment.p_type != PT_NOTE) continue;
        const char *at = reinterpret_cast<const char *>(object->dlpi_addr + segment.p_vaddr);
        const char *const end = at + segment.p_memsz;
        while (static_cast<size_t>(end - at) >= sizeof(ElfW(Nhdr))) {
            const auto *note = reinterpret_cast<const ElfW(Nhdr) *>(at);
            const size_t name_size = (size_t{note->n_namesz} + 3) & ~size_t{3};   // each part is padded to four bytes
            const size_t id_size = (size_t{note->n_descsz} + 3) & ~size_t{3};
            const char *const name = at + sizeof(ElfW(Nhdr));
            if (name_size + id_size > static_cast<size_t>(end - name)) break;
            if (note->n_type == NT_GNU_BUILD_ID && note->n_namesz == 4 && std::memcmp(name, "GNU", 4) == 0) {
                const auto *id = reinterpret_cast<const unsigned char *>(name + name_size);
                const size_t count = note->n_descsz < 20 ? note->n_descsz : 20;
                for (size_t n = 0; n < count; ++n) {
                    g_build[2 * n] = "0123456789abcdef"[id[n] >> 4];
                    g_build[2 * n + 1] = "0123456789abcdef"[id[n] & 15];
                }
                g_build[2 * count] = '\0';
                return 1;
            }
            at = name + name_size + id_size;
        }
    }
    return 1;   // the first object is the program itself, and the only one of interest
}

// Only write(), open() and the like in here: this runs inside a signal handler,
// where malloc, stdio and most of the library may not be called.
void put(int fd, const char *text)
{
    if (write(fd, text, std::strlen(text)) < 0) return;
}

void put_number(int fd, unsigned long value, unsigned base)
{
    char digits[2 + 16 + 1];
    char *end = digits + sizeof(digits) - 1;
    *end = '\0';
    do {
        *--end = "0123456789abcdef"[value % base];
        value /= base;
    } while (value);
    if (base == 16) {
        *--end = 'x';
        *--end = '0';
    }
    put(fd, end);
}

// Copy a small /proc file into the note as it is.
void put_file(int fd, const char *path)
{
    const int in = open(path, O_RDONLY | O_CLOEXEC);
    if (in < 0) return;
    char block[1024];
    for (ssize_t got; (got = read(in, block, sizeof(block))) > 0;) {
        if (write(fd, block, static_cast<size_t>(got)) < 0) break;
    }
    close(in);
}

void on_fault(int sig, siginfo_t *info, void *context)
{
    // The user's own file: never through a link, and not for others to read (it
    // holds addresses out of this process).
    const int fd = open(g_log, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd >= 0) {
        put(fd, "--- Ground0 build ");
        put(fd, g_build);
        put(fd, ", signal ");
        put_number(fd, static_cast<unsigned long>(sig), 10);
        put(fd, ", time ");
        put_number(fd, static_cast<unsigned long>(time(nullptr)), 10);
        put(fd, ", thread ");
        put_number(fd, static_cast<unsigned long>(gettid()), 10);
        put(fd, " of ");
        put_number(fd, static_cast<unsigned long>(getpid()), 10);
        put(fd, ", address ");
        put_number(fd, reinterpret_cast<unsigned long>(info ? info->si_addr : nullptr), 16);
#if defined(__aarch64__)
        // The callers, read straight from the saved registers and the chain of
        // frame records on the stack. This still works when the fault was a jump
        // to a bad address, which leaves the usual unwinder with nothing to go on.
        const mcontext_t &cpu = static_cast<ucontext_t *>(context)->uc_mcontext;
        put(fd, ", pc ");
        put_number(fd, cpu.pc, 16);
        put(fd, ", lr ");
        put_number(fd, cpu.regs[30], 16);
        put(fd, "\ncallers:");
        unsigned long frame = cpu.regs[29];
        unsigned long low = cpu.sp;
        for (int depth = 0; depth < 40; ++depth) {
            // A frame record is two words, above the stack pointer, on the same stack.
            if (frame < low || frame - cpu.sp > 8UL * 1024 * 1024 || (frame & 15)) break;
            const unsigned long *record = reinterpret_cast<const unsigned long *>(frame);
            put(fd, " ");
            put_number(fd, record[1], 16);
            low = frame + 16;
            frame = record[0];
        }
#else
        (void)context;
#endif
        put(fd, "\nmaps:\n");
        put_file(fd, "/proc/self/maps");
        // Last, because it is the one step here that can itself fault.
        put(fd, "backtrace:\n");
        void *frames[48];
        backtrace_symbols_fd(frames, backtrace(frames, 48), fd);
        close(fd);
    }
    // Die of the same signal, so systemd and the journal see what really happened.
    signal(sig, SIG_DFL);
    raise(sig);
}

} // namespace

namespace ground0 {

void record_crashes()
{
    const char *home = std::getenv("HOME");
    if (!home || !*home || std::strlen(home) > 200) return;
    std::snprintf(g_log, sizeof(g_log), "%s/.cache", home);
    mkdir(g_log, 0755);
    std::snprintf(g_log, sizeof(g_log), "%s/.cache/ground0", home);
    mkdir(g_log, 0755);
    std::snprintf(g_log, sizeof(g_log), "%s/.cache/ground0/crash.log", home);
    struct stat info {};
    if (stat(g_log, &info) == 0 && info.st_size > 256 * 1024 && truncate(g_log, 0) != 0) return;

    dl_iterate_phdr(find_build_id, nullptr);
    void *warm[2];
    backtrace(warm, 2);     // loads the unwinder now, so the handler does not have to

    stack_t stack {};
    stack.ss_sp = g_stack;
    stack.ss_size = sizeof(g_stack);
    sigaltstack(&stack, nullptr);

    const int faults[] = {SIGSEGV, SIGBUS, SIGABRT, SIGFPE, SIGILL};
    struct sigaction action {};
    action.sa_sigaction = on_fault;
    action.sa_flags = SA_SIGINFO | SA_ONSTACK;
    sigemptyset(&action.sa_mask);
    for (const int sig : faults) sigaddset(&action.sa_mask, sig);   // a fault while noting one just ends it
    for (const int sig : faults) sigaction(sig, &action, nullptr);
}

} // namespace ground0
