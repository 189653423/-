// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
#include <cstring>
#include <vector>
namespace idroid::network_v6 {
struct Info {
  uint8_t address[16]{},gateway[16]{};
  uint32_t prefix=0;
  bool valid=false,has_default=false;
};
inline uint32_t be32(const uint8_t* p) {
  return uint32_t(p[0])<<24|uint32_t(p[1])<<16|uint32_t(p[2])<<8|p[3];
}
inline bool nonzero(const uint8_t* p) {
  for(unsigned i=0;i<16;++i)if(p[i])return true;
  return false;
}
inline bool linklocal(const uint8_t* p){return p[0]==0xfe&&(p[1]&0xc0)==0x80;}
inline bool decode(const uint8_t (&record)[40],const uint8_t* selected,Info& out){
  const uint32_t prefix=be32(record+32),flags=be32(record+36);
  if(memcmp(record,selected,16)||!nonzero(record)||linklocal(record)||record[0]==0xff||
     prefix>128||flags>1||record[16]==0xff)return false;
  Info value{};
  memcpy(value.address,record,16);
  memcpy(value.gateway,record+16,16);
  value.prefix=prefix;value.has_default=flags;value.valid=true;
  out=value;return true;
}
inline void put16(uint8_t* p,uint16_t v){memcpy(p,&v,2);}
inline void put32(uint8_t* p,uint32_t v){memcpy(p,&v,4);}
inline void mask(uint8_t* out,uint32_t prefix) {
  for(unsigned i=0;i<16;++i) {
    unsigned used=prefix>i*8?prefix-i*8:0;
    out[i]=used>=8?0xff:used?uint8_t(0xffu<<(8-used)):0;
  }
}
inline void sin6(uint8_t* p,const uint8_t* ip,uint32_t scope=0){
  memset(p,0,28);p[0]=28;p[1]=30;
  if(ip)memcpy(p+8,ip,16);
  put32(p+24,scope);
}
inline void append_address(std::vector<uint8_t>& out,uint16_t index,const Info& v){
  size_t base=out.size();out.resize(base+20+2*28,0);
  auto* p=out.data()+base;
  put16(p,76);p[2]=5;p[3]=0x0c;
  put32(p+4,0x04|0x20);put16(p+12,index);
  uint8_t m[16];mask(m,v.prefix);
  sin6(p+20,m);sin6(p+48,v.address);
}
inline void append_route(std::vector<uint8_t>& out,const Info& v,int op,int filter){
  const bool gateway=nonzero(v.gateway);
  const uint32_t flags=0x1|0x40|0x800|(gateway?2:0);
  if((op==2||op==10)&&!(flags&uint32_t(filter)))return;
  const size_t gwlen=gateway?28:20,len=92+28+gwlen+28;
  size_t base=out.size();out.resize(base+len,0);
  auto* p=out.data()+base;
  put16(p,uint16_t(len));p[2]=5;p[3]=op==7?0x14:0x04;
  put16(p+4,4);put32(p+8,flags);put32(p+12,7);
  if(op==7)put32(p+16,1);
  sin6(p+92,nullptr);
  auto* gw=p+120;
  if(gateway)sin6(gw,v.gateway,linklocal(v.gateway)?4:0);
  else {gw[0]=20;gw[1]=18;put16(gw+2,4);gw[4]=6;}
  sin6(gw+gwlen,nullptr);
}
}
