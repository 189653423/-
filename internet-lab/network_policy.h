// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <arpa/inet.h>
#include <sys/socket.h>
#include <cstdint>
#include <string_view>
namespace idroid::network_policy {
constexpr uint32_t result_flags(bool v4,bool v6) {
    return (v4?4u:0u)|(v6?8u:0u)|((v4||v6)?0x20u:0u);
}
constexpr uint32_t interface_flags(bool v4,bool v6) {
    return 0x400u|(v4?0x1000u:0u)|(v6?0x2000u:0u);
}
// NECP flow migration is not implemented. Keep the existing narrowly
// scoped WebKit UDP/443 fail-fast policy for both address families.
inline bool webkit_quic_fallback(std::string_view path,const sockaddr_storage& a,int type){
    if(type!=SOCK_DGRAM||!path.ends_with("/com.apple.WebKit.Networking"))return false;
    if(a.ss_family==AF_INET)return reinterpret_cast<const sockaddr_in&>(a).sin_port==htons(443);
    if(a.ss_family==AF_INET6)return reinterpret_cast<const sockaddr_in6&>(a).sin6_port==htons(443);
    return false;
}
}
