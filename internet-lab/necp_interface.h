// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
#include <cstddef>
#include <cstring>
namespace idroid::necp_interface {
// XNU bsd/net/necp.h, IFXNAMSIZ = 24, IFNET_SIGNATURELEN = 20.
// The older implementation put index at offset 16 instead of 24 and
// omitted the signatures and netmask. No fictitious hardware offloads.
struct Signature { uint8_t bytes[20]; uint8_t length; };
struct Details {
 char name[24];
 uint32_t index,generation,type,delegate,flags,mtu;
 Signature v4_signature,v6_signature;
 uint32_t netmask,broadcast,tso4,tso6,hwcsum;
 uint8_t radio_type,radio_channel,l4s;
};
static_assert(sizeof(Details)==116);
static_assert(offsetof(Details,index)==24);
static_assert(offsetof(Details,netmask)==92);
static_assert(offsetof(Details,radio_type)==112);
inline Details build(uint32_t index,uint32_t addr,uint32_t mask,bool v4,bool v6){
 Details d{};
 if(index!=1&&index!=4)return d;
 memcpy(d.name,index==1?"lo0":"en0",4);
 d.index=index;d.generation=1;d.type=index==1?1:2; // guest loopback and wired virtual Ethernet
 d.mtu=index==1?16384:1500;
 d.flags=0x200; // IFF_MULTICAST on these virtual interfaces
 if(index==4)d.flags|=0x400; // configured guest DNS proxy
 if(v4)d.flags|=0x1000;
 if(v6)d.flags|=0x2000;
 if(addr){
  d.flags|=0x80;d.netmask=mask;
  if(index==4&&mask!=UINT32_MAX){d.flags|=0x100;d.broadcast=addr|~mask;}
 }
 return d;
}
}
namespace idroid::trap {
bool net_necp_interface_details(uint32_t index,bool v4,bool v6,necp_interface::Details& out);
}
