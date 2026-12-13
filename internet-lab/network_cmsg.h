// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <sys/socket.h>
#include <netinet/in.h>
#include <cstdint>
#include <cstring>
#include <vector>
namespace idroid::network_cmsg {
struct Packet { int level=0,type=0,value=0;uint32_t size=0;bool valid=false; };
inline bool read(const void* data,size_t n,int& value) {
  if(n==1){value=*static_cast<const uint8_t*>(data);return true;}
  if(n==sizeof(int)){memcpy(&value,data,sizeof value);return true;}
  return false;
}
inline Packet outgoing(int level,int type,const void* p,size_t n) {
  Packet r{};r.level=level;r.size=sizeof(int);
  if(level==IPPROTO_IP&&type==3)r.type=IP_TOS;
  else if(level==IPPROTO_IPV6&&type==36)r.type=IPV6_TCLASS;
  else if(level==IPPROTO_IPV6&&type==47)r.type=IPV6_HOPLIMIT;
  else return {};
  if(!read(p,n,r.value)||r.value<0||r.value>255)return {};
  r.valid=true;return r;
}
inline Packet incoming(int level,int type,const void* p,size_t n) {
  Packet r{};r.level=level;
  if(level==IPPROTO_IP&&type==IP_TOS){r.type=27;r.size=1;}
  else if(level==IPPROTO_IP&&type==IP_TTL){r.type=24;r.size=1;}
  else if(level==IPPROTO_IPV6&&type==IPV6_TCLASS){r.type=36;r.size=4;}
  else if(level==IPPROTO_IPV6&&type==IPV6_HOPLIMIT){r.type=47;r.size=4;}
  else return {};
  if(!read(p,n,r.value)||r.value<0||r.value>255)return {};
  r.valid=true;return r;
}
inline void append_native(std::vector<uint8_t>& out,int level,int type,const void* data,size_t len) {
  size_t at=out.size();out.resize(at+CMSG_SPACE(len),0);
  auto* h=reinterpret_cast<cmsghdr*>(out.data()+at);
  h->cmsg_level=level;h->cmsg_type=type;h->cmsg_len=CMSG_LEN(len);
  memcpy(CMSG_DATA(h),data,len);
}
inline bool append_guest(uint8_t* dst,uint32_t room,uint32_t& at,const Packet& r,bool* truncated){
  uint32_t len=12+r.size,step=(len+3)&~3u;
  if(!r.valid||at>room||step>room-at){*truncated=true;return false;}
  memset(dst+at,0,step);
  memcpy(dst+at,&len,4);memcpy(dst+at+4,&r.level,4);memcpy(dst+at+8,&r.type,4);
  if(r.size==1)dst[at+12]=uint8_t(r.value);else memcpy(dst+at+12,&r.value,4);
  at+=step;return true;
}
}
