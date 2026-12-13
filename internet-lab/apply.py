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
edit("guest/dns/idroid-dns.c",[
    ('int type, const void* addr) {','int type, const void* addr, int error) {'),
    ('addr ? 0 : -65554','addr ? 0 : error'),
    ('''    uint32_t addresses[16] = {0};
    size_t len = sizeof addresses;
    if (sysctlbyname("net.idroid.resolve4", addresses, &len, (void*)q.host, q.host_len) || len < 4)
      len = 0;
    if (len > sizeof addresses) len = sizeof addresses;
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


# Publish actual IPv6 addresses and default route from Android, matching the
# kernel's selected source before using prefix/gateway. Keep v4 file ABI.
edit("app/src/dev/idroid/panel/NetworkLink.java",[
    ("import java.net.Inet4Address;", "import java.net.Inet4Address;\nimport java.net.Inet6Address;"),
    ("    private void write(LinkProperties properties) {",'''    private void write(LinkProperties properties) {
        write6(properties);
        write4(properties);
    }

    private void write6(LinkProperties properties) {
        File target = new File(file.getParentFile(), "network-v6");
        File tmp = new File(file.getParentFile(), "network-v6.tmp");
        try {
            try (DataOutputStream out = new DataOutputStream(new FileOutputStream(tmp))) {
                if (properties != null) {
                    byte[] gateway = new byte[16];
                    boolean hasDefault = false;
                    for (RouteInfo r : properties.getRoutes()) {
                        if (r.isDefaultRoute() && r.getDestination().getAddress() instanceof Inet6Address) {
                            hasDefault = true;
                            if (r.getGateway() instanceof Inet6Address) gateway = r.getGateway().getAddress();
                            break;
                        }
                    }
                    for (LinkAddress a : properties.getLinkAddresses()) {
                        if (!(a.getAddress() instanceof Inet6Address) || a.getAddress().isLinkLocalAddress() ||
                            a.getAddress().isAnyLocalAddress() || a.getAddress().isLoopbackAddress()) continue;
                        out.write(a.getAddress().getAddress());
                        out.write(gateway);
                        out.writeInt(a.getPrefixLength());
                        out.writeInt(hasDefault ? 1 : 0);
                    }
                }
            }
            if (!tmp.renameTo(target)) throw new IOException("Cannot publish IPv6 routes");
        } catch (IOException e) {
            tmp.delete();
            target.delete();
            Log.w("iDroid", "Cannot update network-v6", e);
        }
    }

    private void write4(LinkProperties properties) {'''),
])
edit("kernel/bsd_if.cpp",[
    ('#include "darwin.h"', '#include "darwin.h"\n#include "network_v6.h"'),
    ('''Sys read_blob(const void* data, uint64_t len, uint64_t oldp, uint64_t oldlenp) {''',
     '''network_v6::Info net_if_info6() {
  network_v6::Info info{};
  int fd = socket(AF_INET6, SOCK_DGRAM | SOCK_CLOEXEC, 0);
  if (fd < 0) return info;
  sockaddr_in6 dest{}, source{};
  dest.sin6_family = AF_INET6;
  dest.sin6_port = htons(80);
  const uint8_t address[16] = {0x20,1,0x0d,0xb8,0,0,0,0,0,0,0,0,0,0,0,1};
  memcpy(&dest.sin6_addr, address, 16);
  socklen_t len = sizeof source;
  bool selected = !connect(fd, reinterpret_cast<sockaddr*>(&dest), sizeof dest) &&
                  !getsockname(fd, reinterpret_cast<sockaddr*>(&source), &len);
  close(fd);
  if (!selected || IN6_IS_ADDR_UNSPECIFIED(&source.sin6_addr) ||
      IN6_IS_ADDR_LINKLOCAL(&source.sin6_addr) || IN6_IS_ADDR_LOOPBACK(&source.sin6_addr)) return info;
  char file[path::kMax + 32];
  snprintf(file, sizeof file, "%s/../network-v6", path::root());
  if (FILE* f = fopen(file, "rb")) {
    uint8_t entry[40];
    while (fread(entry, sizeof entry, 1, f) == 1) {
      if (network_v6::decode(entry, source.sin6_addr.s6_addr, info)) break;
    }
    fclose(f);
  }
  return info;
}

Sys read_blob(const void* data, uint64_t len, uint64_t oldp, uint64_t oldlenp) {'''),
    ('''  out.reserve(512);
  auto append_if''',
     '''  out.reserve(768);
  const auto info6 = net_if_info6();
  auto append_if'''),
    ('''  append_if(4, "en0", 0x06 /* IFT_ETHER */, info.flags(), 1500, kEn0Mac, 6,''',
     '''  if ((af == 0 || af == 30) && (!idx_filter || idx_filter == 1)) {
    network_v6::Info loop{};
    loop.valid = true; loop.address[15] = 1; loop.prefix = 128;
    network_v6::append_address(out, 1, loop);
  }
  append_if(4, "en0", 0x06 /* IFT_ETHER */, info6.valid ? 0x8863 : info.flags(), 1500, kEn0Mac, 6,'''),
    ('''            info.addr != 0, info.addr, info.mask, info.mask != UINT32_MAX);

  return read_blob(out.data(), out.size(), oldp, oldlenp);''',
     '''            info.addr != 0, info.addr, info.mask, info.mask != UINT32_MAX);
  if ((af == 0 || af == 30) && (!idx_filter || idx_filter == 4) && info6.valid)
    network_v6::append_address(out, 4, info6);

  return read_blob(out.data(), out.size(), oldp, oldlenp);'''),
    ('''    put_sin(gw + gwlen, 0);              // NETMASK: 0.0.0.0
  }
  return read_blob(out.data(), out.size(), oldp, oldlenp);''',
     '''    put_sin(gw + gwlen, 0);              // NETMASK: 0.0.0.0
  }
  if (af == 0 || af == 30) {
    const auto info6 = net_if_info6();
    if (info6.valid && info6.has_default)
      network_v6::append_route(out, info6, op, flags_arg);
  }
  return read_blob(out.data(), out.size(), oldp, oldlenp);'''),
])
for name,dest in [("network_v6.h","kernel"),("network_v6_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Publish both families in one configd transaction. A missing family is
# explicitly removed on handover; transient snapshots leave both intact.
edit("guest/dns/idroid-dns.c",[
    ('''struct Lease {
  struct in_addr addr, mask, router;
};''',
     '''struct Lease {
  struct in_addr addr, mask, router;
  struct in6_addr addr6, router6;
  int prefix6;
  int have6;
};'''),
    ('''static int read_lease(struct Lease* lease) {
  memset(lease, 0, sizeof *lease);''',
     '''static int read_lease4(struct Lease* lease) {'''),
    ('''static CFArrayRef one_address(struct in_addr addr) {''',
     '''static int prefix6(const struct in6_addr* mask) {
  int n = 0, ended = 0;
  for (int i = 0; i < 16; ++i)
    for (int bit = 7; bit >= 0; --bit) {
      if (mask->s6_addr[i] & (1u << bit)) {
        if (ended) return -1;
        ++n;
      } else ended = 1;
    }
  return n;
}

// Extract the IPv6 gateway from a bounded Darwin route table. A direct
// default route has no router address and uses a supplemental DNS service.
static int router6_from_table(const uint8_t* table, size_t size, unsigned index,
                              struct in6_addr* router) {
  size_t offset = 0;
  while (offset < size) {
    if (size - offset < sizeof(struct RouteMessage)) return -1;
    struct RouteMessage msg;
    memcpy(&msg, table + offset, sizeof msg);
    if (msg.msglen < sizeof msg || msg.msglen > size - offset) return -1;
    const uint8_t* p = table + offset + sizeof msg;
    size_t left = msg.msglen - sizeof msg;
    const uint8_t* found[kRtaxMax] = {0};
    for (int bit = 0; bit < kRtaxMax; ++bit) {
      if (!(msg.addrs & (1 << bit))) continue;
      if (left < 2) return -1;
      size_t len = p[0];
      size_t step = len ? (len + 3) & ~(size_t)3 : 4;
      if (step > left || (len && len < 2)) return -1;
      found[bit] = p;
      p += step; left -= step;
    }
    const uint8_t* dst = found[kRtaxDst], *gw = found[kRtaxGateway];
    if (msg.index == index && (msg.flags & kRtfGateway) && dst && gw &&
        dst[0] >= 24 && dst[1] == AF_INET6 && gw[0] >= 24 && gw[1] == AF_INET6) {
      struct in6_addr d;
      memcpy(&d, dst + 8, 16);
      if (IN6_IS_ADDR_UNSPECIFIED(&d)) {
        memcpy(router, gw + 8, 16);
        // Darwin may embed the link-local scope in the second word.
        if (IN6_IS_ADDR_LINKLOCAL(router)) { router->s6_addr[2] = 0; router->s6_addr[3] = 0; }
        return 1;
      }
    }
    offset += msg.msglen;
  }
  return 0;
}

static int read_lease6(struct Lease* lease) {
  struct ifaddrs* list = NULL;
  if (getifaddrs(&list)) return -1;
  for (struct ifaddrs* i = list; i; i = i->ifa_next) {
    if (strcmp(i->ifa_name, "en0") || !i->ifa_addr || i->ifa_addr->sa_family != AF_INET6 ||
        !i->ifa_netmask || i->ifa_netmask->sa_family != AF_INET6) continue;
    struct in6_addr addr = ((struct sockaddr_in6*)i->ifa_addr)->sin6_addr;
    if (IN6_IS_ADDR_UNSPECIFIED(&addr) || IN6_IS_ADDR_LOOPBACK(&addr) ||
        IN6_IS_ADDR_LINKLOCAL(&addr) || IN6_IS_ADDR_MULTICAST(&addr)) continue;
    int prefix = prefix6(&((struct sockaddr_in6*)i->ifa_netmask)->sin6_addr);
    if (prefix < 0) continue;
    lease->addr6 = addr; lease->prefix6 = prefix; lease->have6 = 1;
    break;
  }
  freeifaddrs(list);
  if (!lease->have6) return 0;
  unsigned index = if_nametoindex("en0");
  int mib[6] = {CTL_NET, PF_ROUTE, 0, AF_INET6, kNetRtFlags, kRtfGateway};
  size_t size = 0;
  if (!index || sysctl(mib, 6, NULL, &size, NULL, 0)) return -1;
  if (!size) return 1;
  if (size > 1024 * 1024) return -1;
  uint8_t* table = malloc(size);
  if (!table || sysctl(mib, 6, table, &size, NULL, 0)) { free(table); return -1; }
  int result = router6_from_table(table, size, index, &lease->router6);
  free(table);
  return result < 0 ? -1 : 1;
}

static int read_lease(struct Lease* lease) {
  memset(lease, 0, sizeof *lease);
  int v4 = read_lease4(lease), v6 = read_lease6(lease);
  if (v4 < 0 || v6 < 0) return -1;
  return v4 || v6;
}

static CFArrayRef one_address(struct in_addr addr) {'''),
    ('''static int publish(SCDynamicStoreRef store, const struct Lease* lease) {''',
     '''static CFStringRef ipv6_string(const struct in6_addr* addr) {
  char text[INET6_ADDRSTRLEN];
  if (!inet_ntop(AF_INET6, addr, text, sizeof text)) return NULL;
  return CFStringCreateWithCString(NULL, text, kCFStringEncodingUTF8);
}

static CFDictionaryRef ipv6_dictionary(const struct Lease* lease) {
  CFStringRef ip = ipv6_string(&lease->addr6);
  CFNumberRef prefix = CFNumberCreate(NULL, kCFNumberIntType, &lease->prefix6);
  CFStringRef router = IN6_IS_ADDR_UNSPECIFIED(&lease->router6) ? NULL : ipv6_string(&lease->router6);
  if (!ip || !prefix) { if (ip) CFRelease(ip); if (prefix) CFRelease(prefix); if (router) CFRelease(router); return NULL; }
  CFArrayRef addresses = CFArrayCreate(NULL, (const void**)&ip, 1, &kCFTypeArrayCallBacks);
  CFArrayRef prefixes = CFArrayCreate(NULL, (const void**)&prefix, 1, &kCFTypeArrayCallBacks);
  const void* keys[] = {CFSTR("Addresses"), CFSTR("PrefixLength"), CFSTR("InterfaceName"), CFSTR("Router")};
  const void* values[] = {addresses, prefixes, CFSTR("en0"), router};
  CFDictionaryRef result = dictionary(keys, values, router ? 4 : 3);
  CFRelease(ip); CFRelease(prefix); CFRelease(addresses); CFRelease(prefixes);
  if (router) CFRelease(router);
  return result;
}

static int publish(SCDynamicStoreRef store, const struct Lease* lease) {'''),
    ('''  CFStringRef ipv4_key = CFSTR(SERVICE_KEY "IPv4"), dns_key = CFSTR(SERVICE_KEY "DNS");''',
     '''  CFStringRef ipv4_key = CFSTR(SERVICE_KEY "IPv4"), ipv6_key = CFSTR(SERVICE_KEY "IPv6"), dns_key = CFSTR(SERVICE_KEY "DNS");'''),
    ('''    const void* keys[] = {ipv4_key, dns_key};
    CFArrayRef gone = CFArrayCreate(NULL, keys, 2, &kCFTypeArrayCallBacks);''',
     '''    const void* keys[] = {ipv4_key, ipv6_key, dns_key};
    CFArrayRef gone = CFArrayCreate(NULL, keys, 3, &kCFTypeArrayCallBacks);'''),
    ('''    CFDictionaryRef dns = dictionary(dns_keys, dns_values, lease->router.s_addr ? 1 : 2);
    CFRelease(domains);
    const void* keys[] = {ipv4_key, dns_key};
    const void* values[] = {ipv4, dns};
    CFDictionaryRef both = dictionary(keys, values, 2);
    done = store_set(store, both, NULL, NULL);
    CFRelease(both);''',
     '''    CFDictionaryRef dns = dictionary(dns_keys, dns_values,
        (lease->router.s_addr || !IN6_IS_ADDR_UNSPECIFIED(&lease->router6)) ? 1 : 2);
    CFRelease(domains);
    CFDictionaryRef ipv6 = lease->have6 ? ipv6_dictionary(lease) : NULL;
    CFMutableDictionaryRef both = CFDictionaryCreateMutable(NULL, 3,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFMutableArrayRef gone = CFArrayCreateMutable(NULL, 2, &kCFTypeArrayCallBacks);
    if (lease->addr.s_addr) CFDictionarySetValue(both, ipv4_key, ipv4);
    else CFArrayAppendValue(gone, ipv4_key);
    if (ipv6) CFDictionarySetValue(both, ipv6_key, ipv6);
    else CFArrayAppendValue(gone, ipv6_key);
    CFDictionarySetValue(both, dns_key, dns);
    done = (!lease->have6 || ipv6) && store_set(store, both, gone, NULL);
    if (ipv6) CFRelease(ipv6);
    CFRelease(gone);
    CFRelease(both);'''),
    ('''static int still_published(SCDynamicStoreRef store) {
  CFPropertyListRef dns = store_copy(store, CFSTR(SERVICE_KEY "DNS"));
  if (!dns) return 0;
  CFRelease(dns);
  CFPropertyListRef ipv4 = store_copy(store, CFSTR(SERVICE_KEY "IPv4"));
  if (!ipv4) return 0;
  CFRelease(ipv4);
  return 1;
}''',
     '''static int still_published(SCDynamicStoreRef store, const struct Lease* lease) {
  CFPropertyListRef dns = store_copy(store, CFSTR(SERVICE_KEY "DNS"));
  CFPropertyListRef ipv4 = store_copy(store, CFSTR(SERVICE_KEY "IPv4"));
  CFPropertyListRef ipv6 = store_copy(store, CFSTR(SERVICE_KEY "IPv6"));
  int valid = dns && (!!ipv4 == !!lease->addr.s_addr) && (!!ipv6 == !!lease->have6);
  if (dns) CFRelease(dns);
  if (ipv4) CFRelease(ipv4);
  if (ipv6) CFRelease(ipv6);
  return valid;
}'''),
    ('still_published(store)', 'still_published(store, &last)'),
    ('enum { kRecheckSeconds = 10 };','enum { kRecheckSeconds = 2 };'),
    ('''kRecheckSeconds * NSEC_PER_SEC,
                            NSEC_PER_SEC);''',
     '''kRecheckSeconds * NSEC_PER_SEC,
                            200 * NSEC_PER_MSEC);'''),
])


# NECP action 21 is a real source-address selection query, not a flow
# migration event. Use host routing, never invent a local address.
edit("kernel/bsd_net.cpp",[
    ('#include "network_policy.h"', '#include "network_policy.h"\n#include "network_source.h"'),
    ('''  if (a[1] == 9) {  // COPY_INTERFACE''',
     '''  if (a[1] == 21) {  // GET_INTERFACE_ADDRESS
    if (a[3] != 4 || (size != 16 && size != 28)) return Sys::fail(d::EINVAL_);
    uint32_t index;
    memcpy(&index, id, sizeof index);
    uint8_t address[28];
    memcpy(address, buf, size);
    int error = network_source::select(index, address, size);
    if (error) return Sys::fail(d::err(error));
    memcpy(buf, address, size);
    return Sys::ok();
  }
  if (a[1] == 9) {  // COPY_INTERFACE'''),
])
for name,dest in [("network_source.h","kernel"),("network_source_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# All ikernel builds use the Android NDK, even when run on desktop Linux.
# A compile-time __ANDROID__ check alone disabled the documented local
# target. Permit the existing resolv.conf fallback only on a host that
# explicitly opts in at startup; never on an Android runtime.
edit("kernel/main.cpp",[
    ('char g_exe_path[1024];','char g_exe_path[1024];\nbool g_local_dns = false;'),
    ('"[--scratch DIR] [--battery-socket PATH] [--torch-socket PATH] "',
     '"[--scratch DIR] [--battery-socket PATH] [--torch-socket PATH] [--local-dns] "'),
    ('''    else if (!strcmp(argv[i], "--scratch") && i + 1 < argc) scratch = argv[++i];''',
     '''    else if (!strcmp(argv[i], "--local-dns")) {
      if (access("/system/bin/linker64", F_OK) == 0 || access("/system/bin/app_process64", F_OK) == 0)
        usage();
      g_local_dns = true;
    }
    else if (!strcmp(argv[i], "--scratch") && i + 1 < argc) scratch = argv[++i];'''),
])
edit("kernel/bsd_net.cpp",[
    ('namespace idroid { extern char g_exe_path[1024]; }',
     'namespace idroid { extern char g_exe_path[1024]; extern bool g_local_dns; }'),
    ('''#ifdef __ANDROID__
  // No raw DNS fallback on a phone: preserve Private DNS and VPN policy.
  return Sys::fail(d::EIO_);
#else''',
     '''  // A desktop/local operator can enable the old host resolver explicitly.
  // Normal Android launches always use dnsproxyd, including Private DNS.
  if (!g_local_dns) return Sys::fail(d::EIO_);'''),
    ('''  return Sys::ok();
#endif
}

Sys resolve4''',
     '''  return Sys::ok();
}

Sys resolve4'''),
])
edit("scripts/run.sh",[
    ('exec "$IK" --root "$D/root" --panel-port 0 "$@"',
     'exec "$IK" --root "$D/root" --panel-port 0 --local-dns "$@"'),
])
edit("docker/entrypoint.sh",[
    ('exec ikernel --root "$ROOT_DIR" --panel-port "$PANEL_PORT" --refresh "$REFRESH" "$@"',
     'exec ikernel --root "$ROOT_DIR" --panel-port "$PANEL_PORT" --refresh "$REFRESH" --local-dns "$@"'),
    ('exec ikernel --root "$ROOT_DIR" --panel-port "$PANEL_PORT" --refresh "$REFRESH" ${IDROID_ARGS:-} /sbin/launchd',
     'exec ikernel --root "$ROOT_DIR" --panel-port "$PANEL_PORT" --refresh "$REFRESH" --local-dns ${IDROID_ARGS:-} /sbin/launchd'),
])


# libc's sysctlbyname can translate a name to its numerical OID first.
# Without this registration the generic dynamic sysctl path silently
# treats the resolver input as a write and returns no address.
edit("kernel/bsd_sysctl.cpp",[
    ('''    if (nl == sizeof(kResolve4Name) - 1 && !memcmp(nm, kResolve4Name, nl)) {
      int oid = kResolve4Oid;
      memcpy(reinterpret_cast<void*>(a[2]), &oid, 4);
      uint64_t l = 4;
      memcpy(reinterpret_cast<void*>(a[3]), &l, 8);
      return Sys::ok();
    }''',
     '''    int resolver_oid = 0;
    if (nl == sizeof(kResolve4Name) - 1 && !memcmp(nm, kResolve4Name, nl)) resolver_oid = kResolve4Oid;
    if (nl == sizeof(kResolve6Name) - 1 && !memcmp(nm, kResolve6Name, nl)) resolver_oid = kResolve6Oid;
    if (nl == sizeof(kResolveAllName) - 1 && !memcmp(nm, kResolveAllName, nl)) resolver_oid = kResolveAllOid;
    if (resolver_oid) {
      uint64_t cap = 0, l = sizeof resolver_oid;
      if (a[2] && !copy_in(&cap, a[3], sizeof cap)) return Sys::fail(d::EFAULT_);
      if (!copy_out(a[3], &l, sizeof l)) return Sys::fail(d::EFAULT_);
      if (!a[2]) return Sys::ok();
      if (cap < l) return Sys::fail(d::ENOMEM_);
      return copy_out(a[2], &resolver_oid, sizeof resolver_oid) ? Sys::ok() : Sys::fail(d::EFAULT_);
    }'''),
])


# Map real Darwin socket option values to host values, not advisory success.
# TCP keepalive/low-water options are used by long-lived HTTPS connections.
# Datagram traffic class and hop limit are used by QUIC stacks. This does
# not implement NECP flow migration or declare HTTP/3 supported.
edit("kernel/bsd_net.cpp",[
    ('#include "network_source.h"', '#include "network_source.h"\n#include "network_options.h"'),
    ('''  } else if (level == IPPROTO_IP && opt == 3) {
    opt = IP_TOS;
  } else if (level == IPPROTO_TCP && opt == 1) {
    opt = TCP_NODELAY;
  } else if (level == IPPROTO_IPV6 && opt == 27) {
    opt = IPV6_V6ONLY;
  } else if (!out_if) {''',
     '''  } else if (int mapped = network_options::translate(level, opt); mapped >= 0) {
    opt = mapped;
  } else if (!out_if) {'''),
    ('''      case 8: opt = SO_KEEPALIVE; break;
      case 0x20: opt = SO_BROADCAST; break;''',
     '''      case 8: opt = SO_KEEPALIVE; break;
      case 0x10: opt = SO_DONTROUTE; break;
      case 0x20: opt = SO_BROADCAST; break;
      case 0x100: opt = SO_OOBINLINE; break;
      case 0x1080: opt = SO_LINGER; break;'''),
])
for name,dest in [("network_options.h","kernel"),("network_options_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Preserve the existing SCM_RIGHTS validation and torch descriptor guard.
# Also translate the actual IPv4/IPv6 packet metadata used for ECN and
# hop limits. Darwin receives IPv4 TOS/TTL as bytes, Linux TTL as int.
edit("kernel/bsd_net.cpp",[
    ('#include "network_options.h"', '#include "network_options.h"\n#include "network_cmsg.h"'),
    ('''  std::vector<int> fds;
  fds.reserve(kMaxPassedFds);
  for (uint32_t at = 0; at + kDarwinCmsgHeader <= len;) {''',
     '''  std::vector<int> fds;
  fds.reserve(kMaxPassedFds);
  if (len > 65536) return d::EINVAL_;
  for (uint32_t at = 0; at + kDarwinCmsgHeader <= len;) {'''),
    ('''    if (level != kDarwinSolSocket || type != SCM_RIGHTS) return d::ENOTSUP_;
    uint32_t count = (clen - kDarwinCmsgHeader) / 4;''',
     '''    if (level != kDarwinSolSocket || type != SCM_RIGHTS) {
      auto packet = network_cmsg::outgoing(level, type, p + at + kDarwinCmsgHeader,
                                           clen - kDarwinCmsgHeader);
      if (!packet.valid) return d::ENOTSUP_;
      network_cmsg::append_native(out, packet.level, packet.type, &packet.value, sizeof packet.value);
      at += darwin_cmsg_align(clen);
      continue;
    }
    if ((clen - kDarwinCmsgHeader) % sizeof(int)) return d::EINVAL_;
    uint32_t count = (clen - kDarwinCmsgHeader) / 4;'''),
    ('''  out.assign(CMSG_SPACE(fds.size() * sizeof(int)), 0);
  auto* c = reinterpret_cast<cmsghdr*>(out.data());
  c->cmsg_len = CMSG_LEN(fds.size() * sizeof(int));
  c->cmsg_level = SOL_SOCKET;
  c->cmsg_type = SCM_RIGHTS;
  memcpy(CMSG_DATA(c), fds.data(), fds.size() * sizeof(int));''',
     '''  network_cmsg::append_native(out, SOL_SOCKET, SCM_RIGHTS, fds.data(), fds.size() * sizeof(int));'''),
    ('''    if (c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_RIGHTS) continue;
    size_t n = (c->cmsg_len - CMSG_LEN(0)) / sizeof(int);''',
     '''    if (c->cmsg_len < CMSG_LEN(0)) { *truncated = true; break; }
    if (c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_RIGHTS) {
      auto packet = network_cmsg::incoming(c->cmsg_level, c->cmsg_type, CMSG_DATA(c),
                                           c->cmsg_len - CMSG_LEN(0));
      if (packet.valid) network_cmsg::append_guest(dst, room, at, packet, truncated);
      continue;
    }
    size_t n = (c->cmsg_len - CMSG_LEN(0)) / sizeof(int);'''),
    ('''    uint32_t fds = std::min(kMaxPassedFds, control_room / 4);
    control.assign(CMSG_SPACE(fds * sizeof(int)), 0);''',
     '''    uint32_t fds = std::min(kMaxPassedFds, control_room / 4);
    // Enough native alignment overhead for the supported small packet
    // controls, plus the old maximum rights buffer; still bounded.
    control.assign(CMSG_SPACE(fds * sizeof(int)) + 4 * CMSG_SPACE(sizeof(int)), 0);'''),
])
for name,dest in [("network_cmsg.h","kernel"),("network_cmsg_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Experimental stateful NECP candidate. Do not remove the production QUIC
# fallback: no async migration, policy observer or Nexus is implemented.
edit("kernel/bsd_net.cpp",[
    ('#include "network_cmsg.h"', '#include "network_cmsg.h"\n#include "necp_state.h"'),
    ('constexpr uint32_t kInterfaceIndex = 4;', 'necp_state::Registry g_necp;\nconstexpr uint32_t kInterfaceIndex = 4;'),
    ('''  const bool out_if = get && level == IPPROTO_IP && opt == kIpOutIf;''',
     '''  if (level == 0xffff && opt == 0x1111 && (domain == AF_INET || domain == AF_INET6)) {
    necp_state::Id id{};
    if (get) {
      if (!vm::range_in_guest(a[4], 4)) return Sys::fail(d::EFAULT_);
      auto* n = gp<uint32_t>(a[4]);
      if (*n < id.size()) return Sys::fail(d::EINVAL_);
      if (!vm::range_in_guest(a[3], id.size())) return Sys::fail(d::EFAULT_);
      id = g_necp.association(fd);memcpy(gp<void>(a[3]),id.data(),id.size());*n=id.size();
      return Sys::ok();
    }
    if (a[4] != id.size()) return Sys::fail(d::EINVAL_);
    if (!vm::range_in_guest(a[3], id.size())) return Sys::fail(d::EFAULT_);
    memcpy(id.data(),gp<void>(a[3]),id.size());
    int error=g_necp.associate(fd,id);return error?Sys::fail(d::err(error)):Sys::ok();
  }
  const bool out_if = get && level == IPPROTO_IP && opt == kIpOutIf;'''),
    ('''  if (fcntl(static_cast<int>(a[0]), F_GETFD) < 0) return Sys::fail(d::EBADF_);
  auto* id = gp<uint8_t>(a[2]);''',
     '''  int fd=static_cast<int>(a[0]);
  if (!g_necp.is_session(fd)) return Sys::fail(d::EBADF_);
  auto* id = gp<uint8_t>(a[2]);'''),
    ('''  switch (a[1]) {
    case 1:  // ADD
      if (!fill_random(id, 16)) return Sys::fail(d::EIO_);
      id[9] &= ~1;
      return Sys::ok();
    case 2: case 18: return Sys::ok();
    case 4: case 16: case 26: {
      static constexpr uint8_t empty[16]{};
      if (!memcmp(id, empty, 16)) return Sys::fail(d::ENOENT_);''',
     '''  necp_state::Id uuid{};
  memcpy(uuid.data(),id,16);
  switch (a[1]) {
    case 1: { // ADD
      if (!fill_random(uuid.data(),16)) return Sys::fail(d::EIO_);
      uuid[9] &= ~1;
      int e=g_necp.add(fd,uuid,buf,size);
      if(e)return Sys::fail(d::err(e));
      memcpy(id,uuid.data(),16);return Sys::ok();
    }
    case 2: case 18: {
      int e=g_necp.remove(fd,uuid,a[1]==18);
      return e?Sys::fail(d::err(e)):Sys::ok();
    }
    case 3: {
      size_t n=0;int e=g_necp.copy_parameters(fd,uuid,buf,size,n);
      return e?Sys::fail(d::err(e)):Sys::ok(n);
    }
    case 4: case 16: case 26: {'''),
    ('''      if (size < sizeof result) return Sys::fail(d::ERANGE_);
      memcpy(buf, result, sizeof result);
      return Sys::ok(sizeof result);
    }
    case 17:  // ADD_FLOW
      if (size < 36) return Sys::fail(d::EINVAL_);
      if (!fill_random(buf + 16, 16)) return Sys::fail(d::EIO_);
      buf[25] |= 1;
      return Sys::ok();''',
     '''      necp_state::Bytes base(reinterpret_cast<uint8_t*>(result),reinterpret_cast<uint8_t*>(result)+sizeof result);
      size_t n=0;int e=g_necp.result(fd,uuid,std::move(base),buf,size,n,a[1]!=4);
      return e?Sys::fail(d::err(e)):Sys::ok(n);
    }
    case 17: { // ADD_FLOW
      if (size < 36 || size > 4096) return Sys::fail(d::EINVAL_);
      necp_state::FlowRequest request;
      int parsed=necp_state::parse_flow_request(buf,size,request);
      if(parsed){
        ILOG(kMissing,"NECP ADD_FLOW rejected flags=%#x stats=%u size=%zu error=%d",unsigned(request.flags),unsigned(request.count),size,parsed);
        return Sys::fail(d::err(parsed));
      }
      necp_state::Id flow{};
      if(!fill_random(flow.data(),16))return Sys::fail(d::EIO_);
      flow[9]|=1;int e=g_necp.add_flow(fd,uuid,flow,request);
      if(e)return Sys::fail(d::err(e));
      necp_state::clear_unallocated_stats(buf,request);
      memcpy(buf+16,flow.data(),16);return Sys::ok();
    }'''),
    ('''void net_fd_closed(int fd) { set_inert_ctl(fd, false); }''',
     '''void net_fd_closed(int fd) { set_inert_ctl(fd, false); }
void net_necp_before_fork() { g_necp.before_fork(); }
void net_necp_after_fork(bool child) { g_necp.after_fork(child); }
void net_necp_reset() { g_necp.reset(); }
uint64_t net_necp_close_key(int fd) { return g_necp.close_key(fd); }
void net_necp_closed(uint64_t key) { g_necp.closed(key); }'''),
    ('case B_necp_open: *out = host(eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK)); return true;',
     'case B_necp_open: *out = host(g_necp.open(a[0])); return true;'),
])
edit("kernel/proc.cpp",[
    ('namespace idroid::proc {','namespace idroid::trap { void net_necp_before_fork(); void net_necp_after_fork(bool); }\nnamespace idroid::proc {'),
    ('  pid_t child = ::fork();','  trap::net_necp_before_fork();\n  pid_t child = ::fork();'),
    ('  const int saved_errno = errno;\n  hostlink::torch_after_fork','  const int saved_errno = errno;\n  trap::net_necp_after_fork(child == 0);\n  hostlink::torch_after_fork'),
])
edit("kernel/bsd.cpp",[
    ('void net_fd_closed(int fd);','void net_fd_closed(int fd);\nvoid net_necp_reset();\nuint64_t net_necp_close_key(int fd);\nvoid net_necp_closed(uint64_t key);'),
    ('void reset_sync_after_fork() {','void reset_sync_after_fork() {\n  net_necp_reset();'),
    ('      Sys r = host(close(fd));\n      net_lo_closed(lo);','      uint64_t necp = net_necp_close_key(fd);\n      Sys r = host(close(fd));\n      net_necp_closed(necp);\n      net_lo_closed(lo);'),
    ('      Sys r = host(dup2(from, to));\n      net_lo_closed(lo);','      uint64_t necp = from == to ? 0 : net_necp_close_key(to);\n      Sys r = host(dup2(from, to));\n      net_necp_closed(necp);\n      net_lo_closed(lo);'),
    ('      Sys r = host(dup3(from, to, (flags & d::O_CLOEXEC_) ? O_CLOEXEC : 0));\n      net_lo_closed(lo);','      uint64_t necp = net_necp_close_key(to);\n      Sys r = host(dup3(from, to, (flags & d::O_CLOEXEC_) ? O_CLOEXEC : 0));\n      net_necp_closed(necp);\n      net_lo_closed(lo);'),
])
for name,dest in [("necp_state.h","kernel"),("necp_state_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# NECP completion notification and wildcard copy are required by the
# Network.framework dispatch source. Only report real endpoint changes.
edit("kernel/bsd_net.cpp",[
    ('''  if (!result.err || result.err == d::EINPROGRESS_) kevent::socket_connecting(fd);
  return result;''',
     '''  if (!result.err || result.err == d::EINPROGRESS_) kevent::socket_connecting(fd);
  if (!result.err) g_necp.socket_changed(fd);
  return result;'''),
    ('''      if (getsockopt(fd, level, opt, &value, len) < 0) return Sys::fail(d::err(errno));
      if (value) value = d::err(value);''',
     '''      if (getsockopt(fd, level, opt, &value, len) < 0) return Sys::fail(d::err(errno));
      g_necp.socket_changed(fd);
      if (value) value = d::err(value);'''),
    ('''  if (a[3] != 16) return Sys::fail(d::EINVAL_);
  necp_state::Id uuid{};
  memcpy(uuid.data(),id,16);''',
     '''  const bool copy_result = a[1] == 4 || a[1] == 16 || a[1] == 26;
  if (a[3] != 16 && !(copy_result && !a[2] && !a[3])) return Sys::fail(d::EINVAL_);
  if (a[3] && !a[2]) return Sys::fail(d::EFAULT_);
  necp_state::Id uuid{};
  if (a[3]) memcpy(uuid.data(),id,16);'''),
    ('g_necp.result(fd,uuid,std::move(base),buf,size,n,a[1]!=4)',
     'g_necp.result(fd,uuid,std::move(base),buf,size,n,a[1]!=4,a[1]==26)'),
    ('void net_necp_reset() { g_necp.reset(); }',
     'void net_necp_reset() { g_necp.reset(); }\nvoid net_necp_socket_changed(int fd) { g_necp.socket_changed(fd); }'),
])
edit("kernel/kevent.cpp",[
    ('namespace idroid::kevent {',
     'namespace idroid::trap { void net_necp_socket_changed(int); }\nnamespace idroid::kevent {'),
    ('''        if (k.kev.filter == EVFILT_SOCK) {
          if (!k.sock_connected) {''',
     '''        if (k.kev.filter == EVFILT_SOCK) {
          trap::net_necp_socket_changed(fd);
          if (!k.sock_connected) {'''),
])


# Endpoint-aware NECP path selection: actual loopback uses lo0, not en0.
# Keep the old WebKit UDP/443 fail-fast on the production branch.
edit("kernel/bsd_net.cpp",[
    ('''    else if (req_index == 1) iface = {"lo0", 1, 1, 1, 0, 0, 16384};''',
     '''    else if (req_index == 1) iface = {"lo0", 1, 1, 1, 0, network_policy::interface_flags(true, true), 16384};'''),
    ('''      if ((ep.srcif && ep.srcif != kInterfaceIndex) || a[5]) { *out = Sys::fail(d::ENOTSUP_); return true; }''',
     '''      if ((ep.srcif && ep.srcif != kInterfaceIndex && ep.srcif != 1) || a[5]) { *out = Sys::fail(d::ENOTSUP_); return true; }'''),
    ('''      int e = dst.read(ep.dst, ep.dst_len);
      // WebKit retries QUIC path migration indefinitely''',
     '''      int e = dst.read(ep.dst, ep.dst_len);
      if (!e && ep.srcif == 1 && !loopback(dst.storage)) e = d::err(ENETUNREACH);
      // WebKit retries QUIC path migration indefinitely'''),
])


# Darwin SO_NREAD is a read-only query: stream bytes, or the next
# datagram's payload length. Linux FIONREAD has those same semantics.
# Do not consume a byte, peek with a guessed buffer, or fabricate readiness.
edit("kernel/bsd_net.cpp",[
    ('''  const bool out_if = get && level == IPPROTO_IP && opt == kIpOutIf;''',
     '''  if (level == 0xffff && opt == 0x1020) {
    if (!get) return Sys::fail(d::ENOPROTOOPT_);
    if (!vm::range_in_guest(a[4], sizeof(uint32_t))) return Sys::fail(d::EFAULT_);
    auto* n = gp<uint32_t>(a[4]);
    if (*n < sizeof(int)) return Sys::fail(d::EINVAL_);
    if (!vm::range_in_guest(a[3], sizeof(int))) return Sys::fail(d::EFAULT_);
    int count = 0;
    if (network_options::readable_bytes(fd, count) < 0) return Sys::fail(d::err(errno));
    memcpy(gp<void>(a[3]), &count, sizeof count);
    *n = sizeof count;
    return Sys::ok();
  }
  const bool out_if = get && level == IPPROTO_IP && opt == kIpOutIf;'''),
    ('''      if (!getpeername(fd, reinterpret_cast<sockaddr*>(&peer), &size)) value = kInterfaceIndex;''',
     '''      if (!getpeername(fd, reinterpret_cast<sockaddr*>(&peer), &size)) value = loopback(peer) ? 1 : kInterfaceIndex;'''),
])


# IP_OUT_IF is the actual selected guest interface; the inherited HTTP
# fixture connects to 127.0.0.1 and must expect lo0, not the default en0.
# Keep the assertion and the subsequent HTTP response check mandatory.
edit("tests/guest/network.c",[
    ('''  if (getsockopt(fd, IPPROTO_IP, ip_out_if, &index, &len) || len != sizeof index || index != 4) return 1;''',
     '''  unsigned loop_index = if_nametoindex("lo0");
  if (!loop_index || getsockopt(fd, IPPROTO_IP, ip_out_if, &index, &len) ||
      len != sizeof index || index != (int)loop_index) {
    fprintf(stderr, "loopback IP_OUT_IF: actual=%d expected=%u\\n", index, loop_index);
    return 1;
  }'''),
])


# Fresh TCP sockets on Linux poll as HUP before connect/listen. Darwin's
# read filter must not deliver that as EOF to Network.framework. Arm once
# connect/listen actually starts, preserving real EOF after connection.
shutil.copyfile(here/"tcp_readiness.h",src/"kernel/tcp_readiness.h")
shutil.copyfile(here/"tcp_readiness_test.cpp",src/"tests/host/tcp_readiness_test.cpp")
edit("kernel/kevent.cpp",[
    ('#include <sys/socket.h>', '#include <sys/socket.h>\n#include "tcp_readiness.h"'),
    ('''  if (k.in_epoll || !epoll_events(k)) return;
  k.in_epoll = true;''',
     '''  if (k.in_epoll || !epoll_events(k)) return;
  int fd = static_cast<int>(k.kev.ident);
  if (k.kev.filter == EVFILT_READ &&
      tcp_readiness::fresh(fd, is_sock_connecting(fd))) return;
  k.in_epoll = true;'''),
    ('''    if (k.used && !k.dying && k.kev.ident == uint64_t(fd) && k.kev.filter == EVFILT_SOCK) epoll_arm(i);''',
     '''    if (k.used && !k.dying && k.kev.ident == uint64_t(fd) &&
        (k.kev.filter == EVFILT_SOCK || k.kev.filter == EVFILT_READ)) epoll_arm(i);'''),
    ('''void fd_replaced(int fd) {''',
     '''void socket_listening(int fd) {
  KevHold h;
  for (int i = 0; i < g_knote_end; ++i) {
    auto& k = g_knotes[i];
    if (k.used && !k.dying && k.kev.ident == uint64_t(fd) &&
        k.kev.filter == EVFILT_READ) epoll_arm(i);
  }
}

void fd_replaced(int fd) {'''),
])
edit("kernel/kevent.h",[
    ('void socket_connecting(int fd);', 'void socket_connecting(int fd);\nvoid socket_listening(int fd);'),
])
edit("kernel/bsd_net.cpp",[
    ('''    case B_listen: *out = listen_socket(fd, static_cast<int>(a[1])); return true;''',
     '''    case B_listen:
      *out = listen_socket(fd, static_cast<int>(a[1]));
      if (!out->err) kevent::socket_listening(fd);
      return true;'''),
])
edit("tests/guest/network.c",[
    ('''  int kq = kqueue();
  struct kevent64_s ev = {.ident = fd, .filter = sock_filter, .flags = EV_ADD | EV_ONESHOT,''',
     '''  int kq = kqueue();
  struct kevent64_s read_before = {.ident = fd, .filter = EVFILT_READ, .flags = EV_ADD};
  struct kevent64_s early;
  struct timespec quiet = {0, 100000000};
  if (kevent64(kq, &read_before, 1, &early, 1, 0, &quiet) != 0) {
    fprintf(stderr, "fresh TCP incorrectly readable before connect\\n");
    return 1;
  }
  struct kevent64_s ev = {.ident = fd, .filter = sock_filter, .flags = EV_ADD | EV_ONESHOT,'''),
])


# Mach THREAD_IDENTIFIER_INFO / THREAD_BASIC_INFO for real guest pthreads.
# Publish the new thread's identity before bsdthread_create returns; a
# concurrent thread_info immediately after pthread_create must see it.
shutil.copyfile(here/"thread_accounting.h",src/"kernel/thread_accounting.h")
edit("kernel/threads.h",[
    ('uint32_t tsd_offset;', 'uint32_t tsd_offset;\n  uint64_t dispatch_queue_offset;'),
    ('void spawn(const GuestRegs& r, uint32_t thread_port);','int spawn(const GuestRegs& r, uint32_t thread_port);'),
])
edit("kernel/bsd.cpp",[
    ('''        memcpy(&threads::g_reg.tsd_offset, data + 24, 4);''',
     '''        memcpy(&threads::g_reg.tsd_offset, data + 24, 4);
        uint64_t dispatch_offset = 0;
        memcpy(&dispatch_offset, data + 8, 8);
        const uint64_t tsd_offset = threads::g_reg.tsd_offset;
        const uint64_t pthsize = threads::g_reg.pthread_size;
        threads::g_reg.dispatch_queue_offset = tsd_offset <= pthsize &&
            pthsize - tsd_offset >= sizeof(uint64_t) &&
            dispatch_offset <= pthsize - tsd_offset - sizeof(uint64_t) ? dispatch_offset : 0;'''),
])
edit("kernel/threads.cpp",[
    ('#include <new>', '#include <new>\n#include <memory>'),
    ('  Worker* worker = nullptr;\n};','  Worker* worker = nullptr;\n  std::shared_ptr<std::atomic<int>> ready{};\n};'),
    ('''  th->thread_port = s.port;
  ILOG(kTrap, "  thread port %#x is host tid %d", s.port, th->host_tid);''',
     '''  if (s.worker) __atomic_store_n(&th->thread_port,s.port,__ATOMIC_RELEASE);
  ILOG(kTrap, "  thread port %#x is host tid %d", s.port, th->host_tid);'''),
    ('''  th->tsd = s.regs.x18;
  set_port_slot(s.regs);
  idroid_enter_guest_regs(&s.regs.x[0]);''',
     '''  __atomic_store_n(&th->tsd,s.regs.x18,__ATOMIC_RELEASE);
  set_port_slot(s.regs);
  __atomic_store_n(&th->thread_port,s.port,__ATOMIC_RELEASE);
  if(s.ready){
    s.ready->store(1,std::memory_order_release);
    futex(s.ready.get(),FUTEX_WAKE_PRIVATE,1);
    s.ready.reset();
  }
  idroid_enter_guest_regs(&s.regs.x[0]);'''),
    ('''void spawn(const GuestRegs& r, uint32_t port) {
  auto* s = new Start{r, port};''',
     '''int spawn(const GuestRegs& r, uint32_t port) {
  auto ready = std::make_shared<std::atomic<int>>(0);
  auto* s = new Start{r, port};
  s->ready = ready;'''),
    ('''  create_host_thread(&t, &attr, host_thread_main, s);
  pthread_attr_destroy(&attr);
}''',
     '''  int error=create_host_thread(&t, &attr, host_thread_main, s);
  pthread_attr_destroy(&attr);
  if(error){delete s;return error;}
  while(!ready->load(std::memory_order_acquire)) futex(ready.get(),FUTEX_WAIT_PRIVATE,0);
  return 0;
}'''),
    ('''  spawn(r, port);
  ILOG(kTrap, "  bsdthread_create:''',
     '''  int error=spawn(r, port);
  if(error){
    *reinterpret_cast<uint32_t*>(r.x18 + g_reg.mach_thread_self_offset)=0;
    ipc::kobject_destroy(port);
    ipc::port_deallocate(port);
    return trap::Sys::fail(darwin::err(error));
  }
  ILOG(kTrap, "  bsdthread_create:'''),
])
edit("kernel/signals.h",[
    ('int thread_get_state_port(uint32_t port, uint32_t flavor, uint32_t* out, uint32_t* count);',
     'int thread_get_state_port(uint32_t port, uint32_t flavor, uint32_t* out, uint32_t* count);\nint thread_info_port(uint32_t port,uint32_t flavor,uint32_t* out,uint32_t* count);'),
])
edit("kernel/signals.cpp",[
    ('#include "trap.h"', '#include "trap.h"\n#include "threads.h"\n#include "thread_accounting.h"'),
    ('''int thread_get_state_port(uint32_t port, uint32_t flavor, uint32_t* out, uint32_t* count) {''',
     '''int thread_info_port(uint32_t port,uint32_t flavor,uint32_t* out,uint32_t* count){
  int tid=0,suspends=0;uint64_t tsd=0;
  {
    RetiredHold hold;
    ThreadHost* th=live_find(port);
    if(!th)return 4;
    tid=th->host_tid;
    tsd=__atomic_load_n(&th->tsd,__ATOMIC_ACQUIRE);
    suspends=load(&th->suspend_count);
  }
  if(flavor==4){ // THREAD_IDENTIFIER_INFO: same host TID as thread_selfid.
    if(*count<6)return 4;
    uint64_t result[3]={static_cast<uint64_t>(tid),tsd,
        tsd?tsd+threads::g_reg.dispatch_queue_offset:0};
    memcpy(out,result,sizeof result);*count=6;return 0;
  }
  if(flavor==3){
    if(*count<10)return 4;
    thread_accounting::Basic data{};
    if(!thread_accounting::read_basic(tid,suspends,data))return 5;
    memcpy(out,&data,sizeof data);*count=10;return 0;
  }
  if(flavor==10){
    if(*count<5)return 4;
    thread_accounting::Timeshare data{};
    int error=thread_accounting::read_timeshare(tid,data);
    if(error)return error;
    memcpy(out,&data,sizeof data);*count=5;return 0;
  }
  ILOG(kMissing,"thread_info unsupported flavor %u count %u",flavor,*count);
  return 4;
}

int thread_get_state_port(uint32_t port, uint32_t flavor, uint32_t* out, uint32_t* count) {'''),
])
edit("kernel/mig.cpp",[
    ('''    case gen::MIG_thread_get_state_to_user: {''',
     '''    case gen::MIG_thread_info: {
      if(kind!=Kobj::kThread){n=r.simple(KERN_INVALID_ARGUMENT);return 0;}
      uint32_t flavor=arg<uint32_t>(rq,0),count=arg<uint32_t>(rq,4);
      uint32_t reply[11]={};
      int kr=thread_info_port(rq.remote,flavor,reply+1,&count);
      ILOG(kTrap,"thread_info flavor %u count %u result %d",flavor,count,kr);
      reply[0]=count;
      n=kr?r.simple(kr):r.simple(KERN_SUCCESS,reply,4*(1+count));
      return 0;
    }
    case gen::MIG_thread_get_state_to_user: {'''),
])


# Return the actual Darwin NECP interface ABI, consistent with getifaddrs.
shutil.copyfile(here/"necp_interface.h",src/"kernel/necp_interface.h")
edit("kernel/bsd_if.cpp",[
    ('#include "network_v6.h"', '#include "network_v6.h"\n#include "necp_interface.h"'),
    ('''Sys net_mib(const int* name, unsigned n, uint64_t oldp, uint64_t oldlenp) {''',
     '''bool net_necp_interface_details(uint32_t index,bool v4,bool v6,necp_interface::Details& out){
  if(index!=1&&index!=4)return false;
  const auto info=index==1?NetIfInfo{htonl(0x7f000001),htonl(0xff000000),0}:net_if_info();
  // Loopback has local routes, not an external default route.
  out=necp_interface::build(index,info.addr,info.mask,index==4&&v4,index==4&&v6);
  return true;
}

Sys net_mib(const int* name, unsigned n, uint64_t oldp, uint64_t oldlenp) {'''),
    ('return answer(lo ? 1u : 3u);  // SIOCGIFFUNCTIONALTYPE',
     'return answer(lo ? 1u : 2u);  // SIOCGIFFUNCTIONALTYPE'),
])
edit("kernel/bsd_net.cpp",[
    ('#include "necp_state.h"', '#include "necp_state.h"\n#include "necp_interface.h"'),
    ('''    struct Interface {
      char name[16];
      uint32_t index, generation, type, delegate, flags, mtu;
    };
    if (a[3] != 4 || size < sizeof(Interface)) return Sys::fail(d::EINVAL_);
    uint32_t req_index = 0;
    memcpy(&req_index, id, sizeof req_index);
    Interface iface{};
    if (req_index == kInterfaceIndex) iface = {"en0", kInterfaceIndex, 1, 3, 0, network_policy::interface_flags(ipv4_route(), ipv6_route()), 1500};
    else if (req_index == 1) iface = {"lo0", 1, 1, 1, 0, network_policy::interface_flags(true, true), 16384};
    else return Sys::fail(d::ENOENT_);
    memset(buf, 0, size);
    memcpy(buf, &iface, sizeof iface);''',
     '''    if (a[3] != 4 || size < sizeof(necp_interface::Details)) return Sys::fail(d::EINVAL_);
    uint32_t req_index=0;memcpy(&req_index,id,4);
    necp_interface::Details iface{};
    if(!net_necp_interface_details(req_index,req_index==4&&ipv4_route(),req_index==4&&ipv6_route(),iface))
      return Sys::fail(d::ENOENT_);
    memcpy(buf,&iface,sizeof iface);'''),
    ('void net_necp_socket_changed(int fd) { g_necp.socket_changed(fd); }',
     'void net_necp_socket_changed(int fd) { g_necp.socket_changed(fd); }\nvoid net_necp_tick() { g_necp.tick(); }'),
])
# Reuse the existing once-per-second kevent watchdog; no new polling
# thread, no persistent fd, and no work in processes without NECP clients.
edit("kernel/kevent.cpp",[
    ('namespace idroid::trap { void net_necp_socket_changed(int); }',
     'namespace idroid::trap { void net_necp_socket_changed(int); void net_necp_tick(); }'),
    ('''      if (now >= watchdog_at) {
        wl_watchdog();''',
     '''      if (now >= watchdog_at) {
        trap::net_necp_tick();
        wl_watchdog();'''),
])



# Darwin reserves large private anonymous ranges lazily. Linux heuristic
# overcommit otherwise rejects WebKit's actual 32 GiB Gigacage mmap with ENOMEM.
# Do not change small allocations, shared mappings, fixed mappings or JIT code.
edit("kernel/bsd.cpp",[
    ('''  if (flags & d::MAP_NORESERVE_) lflags |= MAP_NORESERVE;''',
     '''  if ((flags & d::MAP_NORESERVE_) ||
      (anon && !shared && !(flags & d::MAP_FIXED_) && !(prot & PROT_EXEC) && len >= (1ull << 30)))
    lflags |= MAP_NORESERVE;'''),
])


# XNU distinguishes a peer FIN (NOTE_READCLOSED) from a full disconnect.
# Sending NOTE_DISCONNECTED on EPOLLRDHUP aborts CFNetwork HTTP/1 responses
# with -1005 even while response bytes are queued. Keep genuine terminal
# notifications, never consume SO_ERROR, and avoid rearming an observed FIN.
shutil.copyfile(here/"socket_notes.h",src/"kernel/socket_notes.h")
edit("kernel/kevent.cpp",[
    ('#include "tcp_readiness.h"', '#include "tcp_readiness.h"\n#include "socket_notes.h"'),
    ('  bool sock_connected;  // EVFILT_SOCK: connect completed, now watching for disconnect',
     '  bool sock_connected;  // EVFILT_SOCK: connect completed\n  uint32_t sock_reported;  // observed transitions, not repeated FIN wakeups'),
    ('''    if (!k.sock_connected) return EPOLLOUT;
    return (k.kev.fflags & 0x1000) ? EPOLLRDHUP : 0;''',
     '''    return socket_notes::interest(k.sock_connected,k.kev.fflags,k.sock_reported);'''),
    ('''          if (!k.sock_connected) {
            bool failed = (events & (EPOLLERR | EPOLLHUP)) != 0;
            k.fired = failed ? 0x1000 : 0x800;  // disconnected / connected
            if (!failed) k.sock_connected = true;
            if (!(k.kev.fflags & k.fired)) {
              if (!failed && (k.kev.fflags & 0x1000)) k.in_epoll = true;
              continue;
            }
          } else {
            k.fired = 0x1000;  // disconnected
            if (!(k.kev.fflags & k.fired)) continue;
          }''',
     '''          const uint32_t observed=socket_notes::transition(k.sock_connected,events);
          k.fired=observed & k.kev.fflags & ~k.sock_reported;
          k.sock_reported |= k.fired | (observed & socket_notes::disconnected);
          if (!k.fired) {
            // Do not spin on an unclassified persistent host EPOLLERR.
            if (!(events & EPOLLERR) && epoll_events(k)) k.in_epoll=true;
            continue;
          }'''),
])


# Real regular-file AIO. Full boot produced 318902145 unsupported aio_write
# calls. Perform the actual file operation on a bounded lazy worker and
# publish its real result to the guest's registered completion queue.
shutil.copyfile(here/"aio_queue.h",src/"kernel/aio_queue.h")

edit("kernel/kevent.h",[
    ('trap::Sys kqueue_create();', '''trap::Sys kqueue_create();
uint64_t aio_reserve(int fd,uint64_t key,uint64_t udata);
void aio_complete(uint64_t token,int error,int64_t result);
bool aio_pending(uint64_t token);
void aio_discard(uint64_t token);'''),
])
edit("kernel/kevent.cpp",[
    ('#include <atomic>', '#include <atomic>\n#include <cerrno>'),
    ('EVFILT_READ = -1, EVFILT_WRITE = -2, EVFILT_VNODE', 'EVFILT_READ = -1, EVFILT_WRITE = -2, EVFILT_AIO = -3, EVFILT_VNODE'),
    ('  uint32_t sock_reported;  // observed transitions, not repeated FIN wakeups',
     '  uint32_t sock_reported;  // observed transitions, not repeated FIN wakeups\n  uint64_t aio_token;'),
    ('int apply(int kq, const Kev& c) {', '''int apply(int kq, const Kev& c) {
  // AIO knotes are created by aio_read/write, not user EV_ADD.
  if(c.filter==EVFILT_AIO && (c.flags&EV_ADD))return d::EINVAL_;'''),
    ('''    case EVFILT_TIMER:
      out->data = k.fired;''', '''    case EVFILT_AIO:
      // Darwin EVFILT_AIO returns error and ssize_t result in ext[0:2].
      // The one-shot event owns its completion until it is collected.
      k.active=false;
      break;
    case EVFILT_TIMER:
      out->data = k.fired;'''),
    ('''void socket_connecting(int fd) {''', '''static uint64_t aio_generation=0;
static int aio_slot(uint64_t token){
  unsigned low=static_cast<unsigned>(token&0xffff);
  if(!low||low>kMaxKnotes)return -1;
  int i=static_cast<int>(low-1);const auto& k=g_knotes[i];
  return k.used&&!k.dying&&k.kev.filter==EVFILT_AIO&&k.aio_token==token ? i:-1;
}

uint64_t aio_reserve(int fd,uint64_t key,uint64_t udata){
  KevHold h;
  int q=kq_from_fd(fd);
  if(q<0){errno=EBADF;return 0;}
  if(find(q,key,EVFILT_AIO,0,false)>=0){errno=EAGAIN;return 0;}
  int i=free_knote();
  if(i<0){errno=EAGAIN;return 0;}
  auto& k=g_knotes[i];k={};
  attach_knote(i,q);k.enabled=true;
  k.kev.ident=key;k.kev.filter=EVFILT_AIO;
  k.kev.flags=EV_ADD|EV_ENABLE|EV_CLEAR|EV_ONESHOT;
  k.kev.udata=udata;
  k.aio_token=(++aio_generation<<16)|static_cast<unsigned>(i+1);
  return k.aio_token;
}

void aio_complete(uint64_t token,int error,int64_t result){
  KevHold h;int i=aio_slot(token);if(i<0)return;
  auto& k=g_knotes[i];
  k.kev.fflags=1;
  k.kev.ext[0]=error?d::err(error):0;
  k.kev.ext[1]=static_cast<uint64_t>(result);
  activate(i);
}
bool aio_pending(uint64_t token){KevHold h;return aio_slot(token)>=0;}
void aio_discard(uint64_t token){KevHold h;int i=aio_slot(token);if(i>=0)drop(i);}

void socket_connecting(int fd) {'''),
    ('''  if (queue >= 0) g_kqs[queue].fd = -2;''',
     '''  if (queue >= 0) {
    for(int i=0;i<g_knote_end;++i)
      if(g_knotes[i].used&&g_knotes[i].kq==queue&&g_knotes[i].kev.filter==EVFILT_AIO)drop(i);
    g_kqs[queue].fd=-2;
  }'''),
])
edit("kernel/bsd.cpp",[
    ('#include "bsd_fd.h"', '#include "bsd_fd.h"\n#include "aio_queue.h"'),
    ('''Sys host(long r) { return r < 0 ? Sys::fail(d::err(errno)) : Sys::ok(static_cast<uint64_t>(r)); }''',
     '''Sys host(long r) { return r < 0 ? Sys::fail(d::err(errno)) : Sys::ok(static_cast<uint64_t>(r)); }

guest_aio::Queue g_guest_aio({kevent::aio_reserve,kevent::aio_complete,kevent::aio_pending,kevent::aio_discard});
bool aio_copyin(uint64_t addr,void* out,size_t size){
  if(!vm::range_in_guest(addr,size))return false;
  iovec local{out,size},remote{reinterpret_cast<void*>(addr),size};
  return process_vm_readv(getpid(),&local,1,&remote,1,0)==static_cast<ssize_t>(size);
}
Sys aio_status(int error){return error?Sys::fail(d::err(error)):Sys::ok();}
Sys aio_call(int n,const uint64_t* a){
  using guest_aio::Op;
  switch(n){
    case B_aio_error: {
      int status=0;int e=g_guest_aio.error(a[0],status);
      return e?Sys::fail(d::err(e)):Sys::ok(status?d::err(status):0);
    }
    case B_aio_return:{
      int64_t result=0;int e=g_guest_aio.take(a[0],result);
      return e?Sys::fail(d::err(e)):Sys::ok(static_cast<uint64_t>(result));
    }
    case B_aio_cancel:{
      int fd=static_cast<int>(a[0]);
      if(fd==kLogFd||g_guest_aio.internal(fd)||fcntl(fd,F_GETFD)<0)return Sys::fail(d::EBADF_);
      int result=0;int e=g_guest_aio.cancel(fd,a[1],result);
      return e?Sys::fail(d::err(e)):Sys::ok(result);
    }
    case B_aio_suspend: case B_aio_suspend_nocancel:{
      int count=static_cast<int>(a[1]);uint64_t keys[128];
      if(count<1||count>128)return Sys::fail(d::EINVAL_);
      if(!aio_copyin(a[0],keys,count*sizeof(uint64_t)))return Sys::fail(d::EFAULT_);
      timespec ts{},*timeout=nullptr;
      if(a[2]){
        int64_t fields[2];
        if(!aio_copyin(a[2],fields,sizeof fields))return Sys::fail(d::EFAULT_);
        ts.tv_sec=fields[0];ts.tv_nsec=fields[1];timeout=&ts;
      }
      return aio_status(g_guest_aio.suspend(keys,count,timeout));
    }
    case B_aio_read: case B_aio_write: case B_aio_fsync:{
      uint64_t key=n==B_aio_fsync?a[1]:a[0];guest_aio::Control c{};
      if(!aio_copyin(key,&c,sizeof c))return Sys::fail(d::EFAULT_);
      if(c.fd==kLogFd||g_guest_aio.internal(c.fd))return Sys::fail(d::EBADF_);
      Op op=n==B_aio_read?Op::read:n==B_aio_write?Op::write:Op::sync;
      if(n==B_aio_fsync){
        if(a[0]==0x400000)op=Op::datasync;
        else if(a[0]!=0x80)return Sys::fail(d::EINVAL_);
      }
      if(op!=Op::read&&torch::is_inherited_writable(c.fd))return Sys::fail(d::EPERM_);
      if((op==Op::read||op==Op::write)&&c.bytes){
        if(!vm::range_in_guest(c.buffer,c.bytes))return Sys::fail(d::EFAULT_);
        if(op==Op::read)memobj::prepare_write(c.buffer,c.bytes);
      }
      return aio_status(g_guest_aio.submit(key,c,op));
    }
  }
  return Sys::fail(d::ENOSYS_);
}'''),
    ('''void reset_sync_after_fork() {''',
     '''void aio_before_fork(){g_guest_aio.before_fork();}
void aio_after_fork(bool child){g_guest_aio.after_fork(child);}
void aio_shutdown(){g_guest_aio.shutdown();}

void reset_sync_after_fork() {'''),
    ('''    case B_exit: do_exit(static_cast<int>(a[0]));''',
     '''    case B_aio_read: case B_aio_write: case B_aio_fsync:
    case B_aio_error: case B_aio_return: case B_aio_cancel:
    case B_aio_suspend: case B_aio_suspend_nocancel:
      return aio_call(n,a);
    case B_exit: do_exit(static_cast<int>(a[0]));'''),
    ('''    case B_close: case B_close_nocancel: {
      int fd = static_cast<int>(a[0]);
      if (fd == kLogFd) return Sys::fail(d::EBADF_);
      if (fd >= 0) {''',
     '''    case B_close: case B_close_nocancel: {
      int fd = static_cast<int>(a[0]);
      if (fd == kLogFd || g_guest_aio.internal(fd)) return Sys::fail(d::EBADF_);
      if (fd >= 0) {
        g_guest_aio.close_file(fd);'''),
    ('''      if (to == kLogFd) return Sys::fail(d::EBADF_);
      if (from != to && to >= 0 && fcntl(from, F_GETFD) >= 0) {''',
     '''      if (to == kLogFd || g_guest_aio.internal(to) || g_guest_aio.internal(from)) return Sys::fail(d::EBADF_);
      if (from != to && to >= 0 && fcntl(from, F_GETFD) >= 0) {
        g_guest_aio.close_file(to);'''),
    ('''      if (to == kLogFd) return Sys::fail(d::EBADF_);
      if (to >= 0 && fcntl(from, F_GETFD) >= 0) {''',
     '''      if (to == kLogFd || g_guest_aio.internal(to) || g_guest_aio.internal(from)) return Sys::fail(d::EBADF_);
      if (to >= 0 && fcntl(from, F_GETFD) >= 0) {
        g_guest_aio.close_file(to);'''),
])
edit("kernel/proc.cpp",[
    ('namespace idroid::trap { void net_necp_before_fork(); void net_necp_after_fork(bool); }',
     'namespace idroid::trap { void net_necp_before_fork(); void net_necp_after_fork(bool); void aio_before_fork(); void aio_after_fork(bool); void aio_shutdown(); }'),
    ('  trap::net_necp_before_fork();', '  trap::aio_before_fork();\n  trap::net_necp_before_fork();'),
    ('  trap::net_necp_after_fork(child == 0);', '  trap::net_necp_after_fork(child == 0);\n  trap::aio_after_fork(child == 0);'),
    ('''  // Child (or exec in place).
  if (!setexec) {''', '''  // Child (or exec in place).
  if(setexec)trap::aio_shutdown();
  if (!setexec) {'''),
    ('''  threads::kill_others();
  threads::reset_after_fork();''', '''  trap::aio_shutdown();
  threads::kill_others();
  threads::reset_after_fork();'''),
])

# The dual-stack publisher writes/removes IPv6 in the same transaction as
# IPv4 and DNS, including IPv4-only hosts. Authorize only its own IPv6 key.
edit("guest/dns/idroid-dns.entitlements", [
    ("\t\t\t<string>State:/Network/Service/dev.idroid.en0/IPv4</string>", "\t\t\t<string>State:/Network/Service/dev.idroid.en0/IPv4</string>\n\t\t\t<string>State:/Network/Service/dev.idroid.en0/IPv6</string>"),
])

# Darwin local datagram sends must not block when the receiver queue is full.
# Apply the existing sendto/sendmsg policy to write and writev, including guarded variants.
shutil.copyfile(here/"unix_dgram_write.h",src/"kernel/unix_dgram_write.h")
edit("kernel/bsd.cpp", [
    ("#include \"aio_queue.h\"", "#include \"aio_queue.h\"\n#include \"unix_dgram_write.h\""),
    ("long r = write(static_cast<int>(a[0]), gp<void>(a[1]), a[2]);", "long r = unix_dgram_write::write(static_cast<int>(a[0]), gp<void>(a[1]), a[2]);"),
    ("if (r < 0 && net_lo_reconnect(static_cast<int>(a[0]))) r = write(static_cast<int>(a[0]), gp<void>(a[1]), a[2]);", "if (r < 0 && net_lo_reconnect(static_cast<int>(a[0]))) r = unix_dgram_write::write(static_cast<int>(a[0]), gp<void>(a[1]), a[2]);"),
    ("return host(write(static_cast<int>(a[0]), gp<void>(a[2]), a[3]));", "return host(unix_dgram_write::write(static_cast<int>(a[0]), gp<void>(a[2]), a[3]));"),
    ("return host(writev(static_cast<int>(a[0]), gp<iovec>(a[2]), static_cast<int>(a[3])));", "return host(unix_dgram_write::writev(static_cast<int>(a[0]), gp<iovec>(a[2]), static_cast<int>(a[3])));"),
    ("long r = writev(static_cast<int>(a[0]), gp<iovec>(a[1]), static_cast<int>(a[2]));", "long r = unix_dgram_write::writev(static_cast<int>(a[0]), gp<iovec>(a[1]), static_cast<int>(a[2]));"),
    ("        r = writev(static_cast<int>(a[0]), gp<iovec>(a[1]), static_cast<int>(a[2]));", "        r = unix_dgram_write::writev(static_cast<int>(a[0]), gp<iovec>(a[1]), static_cast<int>(a[2]));"),
])
