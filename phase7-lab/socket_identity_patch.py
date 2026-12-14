#!/usr/bin/env python3
"""Candidate correction: report actual socket identity and listening state."""
import sys
from pathlib import Path


def apply(source):
    anchor = "  // A private loopback socket (lo_convert) has its socket-level options, time limits included."
    if source.count(anchor) != 1:
        raise ValueError("socket_option anchor changed")
    patch = r'''  // Real AF_UNIX sockets are not advisory control descriptors. launchd and
  // its clients must see their actual type, pending error and listening state.
  // Keep the existing private-loopback and NECP SO_ERROR paths intact.
  const bool real_local = domain == AF_UNIX && !is_inert_ctl(fd) && lo_bound_port(fd) < 0;
  const bool real_socket = real_local || domain == AF_INET || domain == AF_INET6;
  if (get && level == 0xffff &&
      ((real_socket && opt == 0x0002) ||
       (real_local && (opt == 0x1007 || opt == 0x1008)))) {
    if (!vm::range_in_guest(a[4], sizeof(socklen_t))) return Sys::fail(d::EFAULT_);
    auto* len = gp<socklen_t>(a[4]);
    if (*len < sizeof(int)) return Sys::fail(d::EINVAL_);
    if (!vm::range_in_guest(a[3], sizeof(int))) return Sys::fail(d::EFAULT_);
    int native_opt = opt == 0x0002 ? SO_ACCEPTCONN : opt == 0x1007 ? SO_ERROR : SO_TYPE;
    int value = 0;
    socklen_t native_len = sizeof value;
    if (getsockopt(fd, SOL_SOCKET, native_opt, &value, &native_len) != 0)
      return Sys::fail(d::err(errno));
    if (native_len != sizeof value) return Sys::fail(d::EINVAL_);
    if (native_opt == SO_ERROR && value) value = d::err(value);
    *gp<int>(a[3]) = value;
    *len = sizeof value;
    return Sys::ok();
  }
'''
    return source.replace(anchor, patch + anchor, 1)


if __name__ == "__main__":
    path = Path(sys.argv[1]) / "kernel/bsd_net.cpp"
    path.write_text(apply(path.read_text()))
