"""Trusted Linux launcher: bwrap namespaces plus a mandatory network syscall filter.

The filter is installed by bwrap immediately before its final exec. It is inherited
by every descendant. No user-provided code runs before the filter is active.
Missing libseccomp/filter support aborts; there is no unsandboxed fallback.
"""
import ctypes
import errno
import os
import sys


def network_filter():
    lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_rule_add.restype = ctypes.c_int
    lib.seccomp_export_bpf.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.seccomp_export_bpf.restype = ctypes.c_int
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    context = lib.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW, with explicit network denials below.
    if not context:
        raise RuntimeError("Cannot create mandatory network filter")
    fd = os.memfd_create("aflow-network-filter", 0)
    try:
        # socketpair remains available only for private asyncio self-pipes. No externally
        # connected sockets are inherited. io_uring networking cannot bypass this filter.
        calls = ["socket", "socketcall", "connect", "bind", "listen", "accept", "accept4",
            "sendto", "sendmsg", "sendmmsg", "recvfrom", "recvmsg", "recvmmsg",
            "io_uring_setup", "io_uring_enter", "io_uring_register"]
        for name in calls:
            number = lib.seccomp_syscall_resolve_name(name.encode())
            if number >= 0 and lib.seccomp_rule_add(context, 0x00050000 | errno.EPERM, number, 0) != 0:
                raise RuntimeError("Cannot install required syscall rule: " + name)
        if lib.seccomp_export_bpf(context, fd) != 0:
            raise RuntimeError("Cannot export mandatory network filter")
        os.lseek(fd, 0, os.SEEK_SET)
        os.set_inheritable(fd, True)
        return fd
    finally:
        lib.seccomp_release(context)


if __name__ == "__main__":
    fd = network_filter()
    args = sys.argv[1:]
    separator = args.index("--")
    args[separator:separator] = ["--seccomp", str(fd)]
    os.execv(args[0], args)
