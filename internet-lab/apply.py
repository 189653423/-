#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import sys
import shutil
src=Path(sys.argv[1])
here=Path(__file__).resolve().parent
def edit(path,pairs):
    p=src/path
    s=p.read_text()
    for before,after in pairs:
        if s.count(before)!=1: raise RuntimeError(f"{path}: missing/ambiguous {before[:120]}")
        s=s.replace(before,after)
    p.write_text(s)

# Android's current resolver serializes the family-specific sockaddr.
# Keep the IPv4 API, add IPv6 with the same bounded deadline. No global
# public DNS override; Android remains the authority, including DNS64.
edit("kernel/bsd_net.cpp",[
    ("Sys resolve4(const uint64_t* a) {","static Sys resolve_ip(const uint64_t* a, int family) {"),
    ('"getaddrinfo %.*s ^ 0 2 1 6 0", int(a[5]), name',
     '"getaddrinfo %.*s ^ 0 %d 1 6 0", int(a[5]), name, family'),
    ("dns_proxy::resolve4(fd, query, static_cast<size_t>(n), gp<uint8_t>(a[2]), cap, len, deadline)",
     "dns_proxy::resolve_family(fd, query, static_cast<size_t>(n), gp<uint8_t>(a[2]), cap, len, deadline, family)"),
    ('''  resolve4_linux_dns(name, a[5], gp<uint8_t>(a[2]), cap, len);
  return Sys::ok();
}

bool net_call''',
     '''  if (family == AF_INET) resolve4_linux_dns(name, a[5], gp<uint8_t>(a[2]), cap, len);
  else return Sys::fail(d::ENOTSUP_);
  return Sys::ok();
}

Sys resolve4(const uint64_t* a) { return resolve_ip(a, AF_INET); }
Sys resolve6(const uint64_t* a) { return resolve_ip(a, AF_INET6); }

bool net_call'''),
])
edit("kernel/bsd_sysctl.cpp",[
    ("Sys resolve4(const uint64_t* a);","Sys resolve4(const uint64_t* a);\nSys resolve6(const uint64_t* a);"),
    ('constexpr char kResolve4Name[] = "net.idroid.resolve4";',
     'constexpr char kResolve4Name[] = "net.idroid.resolve4";\nconstexpr char kResolve6Name[] = "net.idroid.resolve6";\nconstexpr int kResolve6Oid = 0x1ffe;'),
    ("if (n == 1 && name[0] == kResolve4Oid) return resolve4(a);",
     "if (n == 1 && name[0] == kResolve4Oid) return resolve4(a);\n  if (n == 1 && name[0] == kResolve6Oid) return resolve6(a);"),
    ("if (a[1] == sizeof(kResolve4Name) - 1 && !memcmp(nm, kResolve4Name, a[1])) return resolve4(a);",
     "if (a[1] == sizeof(kResolve4Name) - 1 && !memcmp(nm, kResolve4Name, a[1])) return resolve4(a);\n  if (a[1] == sizeof(kResolve6Name) - 1 && !memcmp(nm, kResolve6Name, a[1])) return resolve6(a);"),
])
# XPC DNS-SD answers and libc's local DNS server both handle AAAA.
edit("guest/dns/idroid-dns.c",[
    ('addr ? 4 : 0','addr ? (type == 28 ? 16 : 4) : 0'),
    ('''    add_record(results, q.name, 28, NULL);''',
     '''    struct in6_addr addresses6[16];
    size_t len6 = sizeof addresses6;
    if (sysctlbyname("net.idroid.resolve6", addresses6, &len6, (void*)q.host, q.host_len) ||
        len6 > sizeof addresses6 || len6 % 16) len6 = 0;
    if (!len6) add_record(results, q.name, 28, NULL);
    for (size_t i = 0; i < len6 / 16; ++i) add_record(results, q.name, 28, &addresses6[i]);'''),
    ('type == 1 && qclass == 1 && name_len', '(type == 1 || type == 28) && qclass == 1 && name_len'),
    ('''    uint32_t addresses[16];
    size_t size = sizeof addresses;
    name[name_len] = 0;
    if (sysctlbyname("net.idroid.resolve4", addresses, &size, name, name_len)) {
      size = 0;
      out[3] = 0x82; // SERVFAIL: do not negatively cache a transport failure
    }
    if (size > sizeof addresses) size = sizeof addresses;
    if (size / 4 > (sizeof out - len) / 16) out[2] |= 0x02; // TC: not all A records fit
    for (size_t i = 0; i < size / 4 && len + 16 <= sizeof out; ++i, ++count) {
      // The name is the question's (a pointer to offset 12), class IN, a minute.
      const uint8_t rr[12] = {0xc0, kDnsHeader, 0, 1, 0, 1, 0, 0, 0, kDnsTtl, 0, 4};
      memcpy(out + len, rr, sizeof rr);
      memcpy(out + len + sizeof rr, &addresses[i], 4);
      len += 16;
    }''',
     '''    uint8_t addresses[256];
    const size_t width = type == 28 ? 16 : 4;
    size_t size = width * 16;
    name[name_len] = 0;
    if (sysctlbyname(type == 28 ? "net.idroid.resolve6" : "net.idroid.resolve4", addresses, &size, name, name_len) ||
        size > width * 16 || size % width) {
      size = 0;
      out[3] = 0x82;
    }
    if (size / width > (sizeof out - len) / (12 + width)) out[2] |= 0x02;
    for (size_t i = 0; i < size / width && len + 12 + width <= sizeof out; ++i, ++count) {
      const uint8_t rr[12] = {0xc0, kDnsHeader, 0, (uint8_t)type, 0, 1, 0, 0, 0, kDnsTtl, 0, (uint8_t)width};
      memcpy(out + len, rr, sizeof rr);
      memcpy(out + len + sizeof rr, addresses + i * width, width);
      len += 12 + width;
    }'''),
])
# Preserve the previous API and its tests; replace only the response parser.
p=src/"kernel/dns_proxy.h"
s=p.read_text()
start=s.index("// Preserve the existing treatment")
p.write_text(s[:start]+(here/"dns_family.inc").read_text())
for name,dest in [("dns_family_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# The old fixture represented an incomplete 401 header as a valid empty
# answer. Update it to the real protocol, and reject that truncated header.
edit("tests/host/dns_proxy_test.cpp",[
    ("  test({'4','0','1',0},true,0);",
     '''  std::vector<uint8_t> negative={'4','0','1',0,0,0,0,4};
  int32_t e=7; auto* raw=reinterpret_cast<uint8_t*>(&e);
  negative.insert(negative.end(),raw,raw+4); test(negative,true,0);
  test({'4','0','1',0},false,0);'''),
    ("(8 cases)", "(9 cases)"),
])
# One active default-network identity, with callbacks in their documented
# order. Late property/lost events from a retired network are ignored.
edit("app/src/dev/idroid/panel/NetworkLink.java",[
    ('''    private Network active;''','''    private final DefaultNetworkState<Network> state = new DefaultNetworkState<>();'''),
    ('''            current.active = cm.getActiveNetwork();
            current.write(current.active == null ? null : cm.getLinkProperties(current.active));''',
     '''            Network initial = cm.getActiveNetwork();
            current.state.available(initial);
            current.write(initial == null ? null : cm.getLinkProperties(initial));'''),
    ('''    @Override public void onLinkPropertiesChanged(Network network, LinkProperties properties) {
        synchronized (NetworkLink.class) {
            if (current != this) return;
            active = network;
            write(properties);
        }
    }''',
     '''    @Override public void onAvailable(Network network) {
        synchronized (NetworkLink.class) {
            if (current != this) return;
            if (state.available(network)) write(null);
        }
    }

    @Override public void onLinkPropertiesChanged(Network network, LinkProperties properties) {
        synchronized (NetworkLink.class) {
            if (current != this || !state.matches(network)) return;
            write(properties);
        }
    }'''),
    ('''            if (current != this || !network.equals(active)) return;
            active = null;
            write(null);''',
     '''            if (current != this || !state.lost(network)) return;
            write(null);'''),
])
for name,dest in [("DefaultNetworkState.java","app/src/dev/idroid/panel"),("DefaultNetworkStateTest.java","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Resolve both address families with one bounded Android query for the
# Network.framework path; do not make a working IPv4 answer wait for a
# separate IPv6 timeout. Wire record is 20 bytes (tag, 3 zero, address[16]).
edit("kernel/bsd_net.cpp",[
    ('''  if (family == AF_INET) resolve4_linux_dns(name, a[5], gp<uint8_t>(a[2]), cap, len);
  else return Sys::fail(d::ENOTSUP_);
  return Sys::ok();''',
     '''#ifdef __ANDROID__
  // No raw DNS fallback on a phone: preserve Private DNS and VPN policy.
  return Sys::fail(d::EIO_);
#else
  if (family == AF_INET) resolve4_linux_dns(name, a[5], gp<uint8_t>(a[2]), cap, len);
  else if (family == AF_UNSPEC) {
    uint8_t addresses[64];
    size_t bytes = 0;
    resolve4_linux_dns(name, a[5], addresses, sizeof addresses, &bytes);
    while (*len + 20 <= cap && *len / 20 < bytes / 4) {
      auto* record = gp<uint8_t>(a[2]) + *len;
      memset(record, 0, 20);
      record[0] = 4;
      memcpy(record + 4, addresses + (*len / 20) * 4, 4);
      *len += 20;
    }
  } else return Sys::fail(d::ENOTSUP_);
  return Sys::ok();
#endif'''),
    ("Sys resolve6(const uint64_t* a) { return resolve_ip(a, AF_INET6); }",
     "Sys resolve6(const uint64_t* a) { return resolve_ip(a, AF_INET6); }\nSys resolveall(const uint64_t* a) { return resolve_ip(a, AF_UNSPEC); }"),
    ('#include "dns_proxy.h"', '#include "dns_proxy.h"\n#include "network_policy.h"'),
    ('''Sys necp_action(const uint64_t* a) {''',
     '''bool ipv6_route() {
  int fd = socket(AF_INET6, SOCK_DGRAM | SOCK_CLOEXEC, 0);
  if (fd < 0) return false;
  sockaddr_in6 dst{};
  dst.sin6_family = AF_INET6;
  dst.sin6_port = htons(80);
  const uint8_t address[16] = {0x20, 1, 0x0d, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1};
  memcpy(&dst.sin6_addr, address, sizeof address);
  bool ok = connect(fd, reinterpret_cast<sockaddr*>(&dst), sizeof dst) == 0;
  close(fd);
  return ok;
}

Sys necp_action(const uint64_t* a) {'''),
    ('if (req_index == kInterfaceIndex) iface = {"en0", kInterfaceIndex, 1, 3, 0, 0x1400, 1500};',
     'if (req_index == kInterfaceIndex) iface = {"en0", kInterfaceIndex, 1, 3, 0, network_policy::interface_flags(ipv4_route(), ipv6_route()), 1500};'),
    ('''      bool up = ipv4_route();
      Field result[] = {{7, 4, up ? 0x24u : 0u},''',
     '''      const uint32_t path_flags = network_policy::result_flags(ipv4_route(), ipv6_route());
      Field result[] = {{7, 4, path_flags},'''),
    ('''      if (!e && dst.storage.ss_family == AF_INET &&
          reinterpret_cast<sockaddr_in*>(dst.ptr())->sin_port == htons(443) &&
          std::string_view(g_exe_path).ends_with("/com.apple.WebKit.Networking")) {
        int type;
        socklen_t length = sizeof type;
        if (!getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &length) && type == SOCK_DGRAM)
          e = d::err(ENETUNREACH);
      }''',
     '''      if (!e && std::string_view(g_exe_path).ends_with("/com.apple.WebKit.Networking")) {
        int type = 0;
        socklen_t length = sizeof type;
        if (!getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &length) &&
            network_policy::webkit_quic_fallback(g_exe_path, dst.storage, type))
          e = d::err(ENETUNREACH);
      }'''),
])
edit("kernel/bsd_sysctl.cpp",[
    ("Sys resolve6(const uint64_t* a);","Sys resolve6(const uint64_t* a);\nSys resolveall(const uint64_t* a);"),
    ('constexpr int kResolve6Oid = 0x1ffe;', 'constexpr int kResolve6Oid = 0x1ffe;\nconstexpr int kResolveAllOid = 0x1ffd;\nconstexpr char kResolveAllName[] = "net.idroid.resolveall";'),
    ("if (n == 1 && name[0] == kResolve6Oid) return resolve6(a);",
     "if (n == 1 && name[0] == kResolve6Oid) return resolve6(a);\n  if (n == 1 && name[0] == kResolveAllOid) return resolveall(a);"),
    ("if (a[1] == sizeof(kResolve6Name) - 1 && !memcmp(nm, kResolve6Name, a[1])) return resolve6(a);",
     "if (a[1] == sizeof(kResolve6Name) - 1 && !memcmp(nm, kResolve6Name, a[1])) return resolve6(a);\n  if (a[1] == sizeof(kResolveAllName) - 1 && !memcmp(nm, kResolveAllName, a[1])) return resolveall(a);"),
])
# Include the exact affected block in CI output if the pinned source differs.
p=src/"guest/dns/idroid-dns.c"
diagnostic=p.read_text()
begin=diagnostic.find("uint32_t addresses[16] = {0};")
if begin>=0:
    end=diagnostic.find("xpc_object_t event",begin)
    print("PINNED_DNS_XPC_BLOCK\n"+diagnostic[max(0,begin-450):end],flush=True)
edit("guest/dns/idroid-dns.c",[
    ('int type, const void* addr) {','int type, const void* addr, int error) {'),
    ('addr ? 0 : -65554','addr ? 0 : error'),
    ('''    uint32_t addresses[16] = {0};
    size_t len = sizeof addresses;
    if (sysctlbyname("net.idroid.resolve4", addresses, &len, (void*)q.host, q.host_len) || len < 4)
      len = 0;
    xpc_object_t results = xpc_array_create(NULL, 0);
    if (q.want_svcb) add_record(results, q.name, 65, NULL);
    struct in6_addr addresses6[16];
    size_t len6 = sizeof addresses6;
    if (sysctlbyname("net.idroid.resolve6", addresses6, &len6, (void*)q.host, q.host_len) ||
        len6 > sizeof addresses6 || len6 % 16) len6 = 0;
    if (!len6) add_record(results, q.name, 28, NULL);
    for (size_t i = 0; i < len6 / 16; ++i) add_record(results, q.name, 28, &addresses6[i]);
    if (!len) add_record(results, q.name, 1, NULL);
    for (size_t i = 0; i < len / 4; ++i) add_record(results, q.name, 1, &addresses[i]);''',
     '''    uint8_t records[32][20];
    size_t len = sizeof records;
    int failed = sysctlbyname("net.idroid.resolveall", records, &len, (void*)q.host, q.host_len) ||
        len > sizeof records || len % 20;
    if (failed) len = 0;
    for (size_t i = 0; i < len / 20; ++i)
      if (records[i][0] != 4 && records[i][0] != 6) { failed = 1; len = 0; break; }
    xpc_object_t results = xpc_array_create(NULL, 0);
    if (q.want_svcb) add_record(results, q.name, 65, NULL, -65554);
    const int missing = failed ? -65562 : -65554; // transient or no such record
    for (int family = 6; family >= 4; family -= 2) {
      int found = 0;
      for (size_t i = 0; i < len / 20; ++i) {
        if (records[i][0] != family) continue;
        add_record(results, q.name, family == 6 ? 28 : 1, records[i] + 4, 0);
        found = 1;
      }
      if (!found) add_record(results, q.name, family == 6 ? 28 : 1, NULL, missing);
    }'''),
])
for name,dest in [("network_policy.h","kernel"),("network_policy_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)
