"""Unprivileged Linux Landlock file restrictions plus a seccomp syscall allowlist.

Used explicitly on managed hosts that prohibit user namespace mapping. A candidate
starts only after both irreversible restrictions succeed. No credential, evaluator,
task dataset directory or host network capability is granted.
"""
import ctypes
import errno
import os
import platform
import stat


def restrict_files(files):
    if platform.machine() not in {"x86_64", "aarch64"}:
        raise RuntimeError("Unsupported Landlock syscall architecture")
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    abi = libc.syscall(ctypes.c_long(444), ctypes.c_void_p(), ctypes.c_size_t(0), ctypes.c_uint(1))
    if abi < 3:
        raise RuntimeError("Landlock ABI >= 3 is required; execution refused")
    class Ruleset(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64)]
    class PathRule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int)]
    # ABI 3 covers truncate in addition to all original write/create/remove rights.
    attributes = Ruleset((1 << (16 if abi >= 5 else 15)) - 1)
    ruleset = libc.syscall(ctypes.c_long(444), ctypes.byref(attributes), ctypes.c_size_t(ctypes.sizeof(attributes)), ctypes.c_uint(0))
    if ruleset < 0:
        raise RuntimeError("Cannot create Landlock ruleset")
    try:
        paths = ["/usr", "/lib", "/lib64", "/etc/ld.so.cache", "/dev/null", "/dev/urandom", *files]
        for path in paths:
            if not os.path.exists(path):
                continue
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                allowed = (1 << 2) | ((1 << 3) if stat.S_ISDIR(os.fstat(fd).st_mode) else 0)
                rule = PathRule(allowed, fd)
                if libc.syscall(ctypes.c_long(445), ctypes.c_int(ruleset), ctypes.c_int(1), ctypes.byref(rule), ctypes.c_uint(0)) != 0:
                    raise RuntimeError("Cannot install a Landlock path rule")
            finally:
                os.close(fd)
        if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
            raise RuntimeError("Cannot enforce no-new-privileges")
        if libc.syscall(ctypes.c_long(446), ctypes.c_int(ruleset), ctypes.c_uint(0)) != 0:
            raise RuntimeError("Cannot restrict process filesystem access")
    finally:
        os.close(ruleset)


def restrict_syscalls():
    lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    class Comparison(ctypes.Structure):
        _fields_ = [("arg",ctypes.c_uint),("op",ctypes.c_int),("a",ctypes.c_uint64),("b",ctypes.c_uint64)]
    lib.seccomp_rule_add_array.argtypes = [ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint,ctypes.POINTER(Comparison)]
    lib.seccomp_rule_add_array.restype = ctypes.c_int
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_load.restype = ctypes.c_int
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    context = lib.seccomp_init(0x00050000 | errno.EPERM)
    if not context:
        raise RuntimeError("Cannot create syscall allowlist")
    # No socket/connect, exec/fork/clone, ptrace/process_vm/pidfd, signals to
    # other processes, keyring, io_uring, BPF, mounts or global/host IPC syscalls.
    allowed = '''read write readv writev pread64 close close_range lseek fstat newfstatat stat lstat statx
        open openat access faccessat faccessat2 readlink readlinkat getdents getdents64
        chdir getcwd fcntl ioctl mmap mprotect munmap mremap madvise brk
        futex futex_waitv clock_gettime clock_getres clock_nanosleep nanosleep gettimeofday time
        getpid getppid gettid getuid geteuid getgid getegid getgroups uname sysinfo getrandom
        sched_yield sched_getaffinity rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack
        poll ppoll select pselect6 epoll_create epoll_create1 epoll_ctl epoll_wait epoll_pwait epoll_pwait2
        eventfd eventfd2 pipe pipe2 dup dup2 dup3 getrlimit getrusage restart_syscall
        setsockopt getsockopt getsockname getpeername shutdown sendto recvfrom sendmsg recvmsg
        exit exit_group'''.split()
    try:
        for name in allowed:
            number = lib.seccomp_syscall_resolve_name(name.encode())
            if number >= 0 and lib.seccomp_rule_add_array(context,0x7fff0000,number,0,None) != 0:
                raise RuntimeError("Cannot permit required runtime syscall: " + name)
        # Only anonymous AF_UNIX socketpairs for the asyncio self-pipe; no host peer.
        comparison = Comparison(0,4,1,0)  # arg 0 == AF_UNIX (SCMP_CMP_EQ)
        number = lib.seccomp_syscall_resolve_name(b"socketpair")
        if number < 0 or lib.seccomp_rule_add_array(context,0x7fff0000,number,1,ctypes.byref(comparison)) != 0:
            raise RuntimeError("Cannot permit private asyncio pipe")
        if lib.seccomp_load(context) != 0:
            raise RuntimeError("Cannot enforce syscall allowlist")
    finally:
        lib.seccomp_release(context)


def restrict(files):
    # Load the library before Landlock; it lives in /usr or /lib, already allowed.
    ctypes.CDLL("libseccomp.so.2")
    restrict_files(files)
    restrict_syscalls()
