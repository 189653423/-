#!/usr/bin/env python3
"""Fail-closed preflight for an offline, nonroot native guest runtime."""
import fcntl
import os
import resource
import subprocess
import sys


def check(uid, host_net, *, current_uid, current_euid, namespace, interfaces, routes4, routes6, soft, hard):
    if uid <= 0 or current_uid != uid or current_euid != uid:
        raise RuntimeError("guest must use the original nonroot runner uid")
    if namespace == host_net:
        raise RuntimeError("guest is in host network namespace")
    if interfaces != {"lo"} or routes4.strip() or routes6.strip():
        raise RuntimeError("offline network isolation not established")
    if (soft != resource.RLIM_INFINITY and soft < 4097) or (hard != resource.RLIM_INFINITY and hard < 4097):
        raise RuntimeError(f"insufficient host RLIMIT_NOFILE: {soft}/{hard}")


def high_fd_check():
    with open("/dev/null", "rb") as f:
        fd = fcntl.fcntl(f.fileno(), fcntl.F_DUPFD_CLOEXEC, 4096)
        try:
            if fd < 4096:
                raise RuntimeError("high descriptor allocation failed")
        finally:
            os.close(fd)


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: offline_exec.py UID HOST_NET")
    uid, host_net = sys.argv[1:]
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    # ip -o link show reads the current network namespace, unlike a shared sysfs mount.
    links = subprocess.check_output(["ip", "-o", "link", "show"], text=True)
    names = {line.split(": ", 2)[1].split("@", 1)[0] for line in links.splitlines()}
    routes4 = subprocess.check_output(["ip", "route", "show", "default"], text=True)
    routes6 = subprocess.check_output(["ip", "-6", "route", "show", "default"], text=True)
    check(int(uid), host_net, current_uid=os.getuid(), current_euid=os.geteuid(),
          namespace=os.readlink("/proc/self/ns/net"), interfaces=names, routes4=routes4,
          routes6=routes6, soft=soft, hard=hard)
    high_fd_check()
    print("offline namespace verified", flush=True)
    print(f"host preflight uid={uid} nofile={soft}/{hard} fd4096=ok", flush=True)


if __name__ == "__main__":
    main()
