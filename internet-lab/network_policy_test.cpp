// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/network_policy.h"
#include <cassert>
#include <cstdio>
using namespace idroid::network_policy;
int main(){
    assert(result_flags(false,false)==0&&result_flags(true,false)==0x24&&
           result_flags(false,true)==0x28&&result_flags(true,true)==0x2c);
    assert(interface_flags(false,false)==0x400&&interface_flags(true,false)==0x1400&&
           interface_flags(false,true)==0x2400&&interface_flags(true,true)==0x3400);
    const char* wk="/System/com.apple.WebKit.Networking";
    sockaddr_storage a{};
    for(int f:{AF_INET,AF_INET6}){
      a.ss_family=f;
      auto& port=f==AF_INET?reinterpret_cast<sockaddr_in&>(a).sin_port:reinterpret_cast<sockaddr_in6&>(a).sin6_port;
      for(unsigned p=0;p<=65535;p++){
        port=htons(p);
        assert(webkit_quic_fallback(wk,a,SOCK_DGRAM)==(p==443));
        assert(!webkit_quic_fallback(wk,a,SOCK_STREAM));
        assert(!webkit_quic_fallback("/OtherApp",a,SOCK_DGRAM));
      }
    }
    puts("PASS: route state combinations and 393216 WebKit socket policy checks");
}
