/* Fail-closed Linux launcher. Applies to compilers AND submitted programs. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/landlock.h>
#include <seccomp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#ifndef LANDLOCK_ACCESS_FS_TRUNCATE
#define LANDLOCK_ACCESS_FS_TRUNCATE (1ULL << 14)
#endif

static void fail(void) { fputs("Execution isolation unavailable\n", stderr); _exit(125); }
static void path_rule(int fd, const char *path, uint64_t access, int required) {
    int p = open(path, O_PATH | O_CLOEXEC);
    if (p < 0) { if (required) fail(); return; }
    struct stat st;
    if (fstat(p, &st)) fail();
    if (!S_ISDIR(st.st_mode)) access &= LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_WRITE_FILE | LANDLOCK_ACCESS_FS_EXECUTE;
    struct landlock_path_beneath_attr rule = { .allowed_access = access, .parent_fd = p };
    if (syscall(SYS_landlock_add_rule, fd, LANDLOCK_RULE_PATH_BENEATH, &rule, 0)) fail();
    close(p);
}
int main(int argc, char **argv) {
    if (argc < 3 || getuid() == 0) fail();
    int abi = syscall(SYS_landlock_create_ruleset, NULL, 0, LANDLOCK_CREATE_RULESET_VERSION);
    if (abi < 3) fail(); /* Includes truncate protection (Linux >= 6.2). */
    uint64_t read = LANDLOCK_ACCESS_FS_EXECUTE | LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_READ_DIR;
    uint64_t write = LANDLOCK_ACCESS_FS_WRITE_FILE | LANDLOCK_ACCESS_FS_REMOVE_DIR | LANDLOCK_ACCESS_FS_REMOVE_FILE |
        LANDLOCK_ACCESS_FS_MAKE_DIR | LANDLOCK_ACCESS_FS_MAKE_REG | LANDLOCK_ACCESS_FS_MAKE_SYM |
        LANDLOCK_ACCESS_FS_REFER | LANDLOCK_ACCESS_FS_TRUNCATE;
    struct landlock_ruleset_attr rules = { .handled_access_fs = read | write |
        LANDLOCK_ACCESS_FS_MAKE_CHAR | LANDLOCK_ACCESS_FS_MAKE_BLOCK | LANDLOCK_ACCESS_FS_MAKE_SOCK | LANDLOCK_ACCESS_FS_MAKE_FIFO };
    int fd = syscall(SYS_landlock_create_ruleset, &rules, sizeof(rules), 0);
    if (fd < 0 || prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) fail();
    path_rule(fd, "/usr", read, 1);
    path_rule(fd, "/lib", read, 1);
    path_rule(fd, "/lib64", read, 0);
    path_rule(fd, "/etc/ld.so.cache", read, 0);
    path_rule(fd, "/etc/alternatives", read, 0);
    path_rule(fd, "/etc/java-17-openjdk", read, 0);
    path_rule(fd, "/proc/cpuinfo", read, 0);
    path_rule(fd, "/proc/meminfo", read, 0);
    path_rule(fd, "/dev/null", LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_WRITE_FILE, 1);
    path_rule(fd, "/dev/urandom", LANDLOCK_ACCESS_FS_READ_FILE, 1);
    path_rule(fd, "/dev/random", LANDLOCK_ACCESS_FS_READ_FILE, 0);
    path_rule(fd, argv[1], read | write, 1);
    if (syscall(SYS_landlock_restrict_self, fd, 0)) fail();
    close(fd);
    scmp_filter_ctx ctx = seccomp_init(SCMP_ACT_ALLOW);
    if (!ctx) fail();
    const char *deny[] = {"socket", "connect", "bind", "listen", "accept", "accept4",
        "setsid", "setpgid", "kill", "tkill", "rt_sigqueueinfo", "pidfd_send_signal", "pidfd_getfd", "ptrace",
        "process_vm_readv", "process_vm_writev", "unshare", "setns", "mount", "umount2",
        "bpf", "userfaultfd", "keyctl", "add_key", "request_key", "reboot", "io_uring_setup",
        "open_by_handle_at", "init_module", "finit_module", "delete_module", NULL};
    for (int i = 0; deny[i]; i++) {
        int nr = seccomp_syscall_resolve_name(deny[i]);
        if (nr != __NR_SCMP_ERROR && seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EPERM), nr, 0)) fail();
    }
    /* JVM/native threads may signal their own process, never the supervisor. */
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EPERM), SCMP_SYS(tgkill), 1,
                        SCMP_A0(SCMP_CMP_NE, getpid()))) fail();
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EPERM), SCMP_SYS(rt_tgsigqueueinfo), 1,
                        SCMP_A0(SCMP_CMP_NE, getpid()))) fail();
    if (seccomp_rule_add(ctx, SCMP_ACT_ERRNO(ENOSYS), SCMP_SYS(clone3), 0)) fail();
    unsigned long new_ns = 0x7e020080UL; /* CLONE_NEW* and CLONE_NEWTIME */
    for (unsigned long bit = 1; bit; bit <<= 1) {
        if ((new_ns & bit) && seccomp_rule_add(ctx, SCMP_ACT_ERRNO(EPERM), SCMP_SYS(clone), 1,
                                             SCMP_A0(SCMP_CMP_MASKED_EQ, bit, bit))) fail();
    }
    if (seccomp_load(ctx)) fail();
    seccomp_release(ctx);
    struct rlimit cpu = {20, 20}, file = {8 * 1024 * 1024, 8 * 1024 * 1024}, core = {0, 0}, files = {64, 64};
    if (setrlimit(RLIMIT_CPU, &cpu) || setrlimit(RLIMIT_FSIZE, &file) ||
        setrlimit(RLIMIT_CORE, &core) || setrlimit(RLIMIT_NOFILE, &files)) fail();
    execvp(argv[2], argv + 2);
    fail();
}
