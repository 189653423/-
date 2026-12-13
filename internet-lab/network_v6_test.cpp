// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/network_v6.h"
#include <cassert>
#include <cstdio>
using namespace idroid::network_v6;
static uint32_t word(const uint8_t* p){uint32_t x;memcpy(&x,p,4);return x;}
int main(){
 uint8_t r[40]={0x20,1,0xdb,8};r[15]=1;r[16]=0xfe;r[17]=0x80;r[31]=1;r[39]=1;
 for(unsigned i=0;i<100000;++i){
   r[14]=uint8_t(i);r[35]=i%129;Info v{};
   assert(decode(r,r,v)&&v.valid&&v.has_default&&v.prefix==i%129);
   std::vector<uint8_t> b;append_address(b,4,v);
   assert(b.size()==76&&b[3]==12&&b[21]==30&&b[49]==30);
   assert(memcmp(b.data()+56,r,16)==0);
   unsigned ones=0;
   for(unsigned j=28;j<44;j++)for(unsigned bit=0;bit<8;bit++)ones+=(b[j]>>bit)&1;
   assert(ones==v.prefix);
   append_route(b,v,2,2);
   auto* p=b.data()+76;
   assert(b.size()==76+176&&p[3]==4&&word(p+8)==0x843&&word(p+144)==4);
   uint8_t other[16];memcpy(other,r,16);other[15]^=1;Info no{};
   assert(!decode(r,other,no)&&!no.valid);
 }
 Info v{};r[35]=129;assert(!decode(r,r,v));r[35]=64;r[39]=2;assert(!decode(r,r,v));
 r[39]=1;memset(r+16,0,16);assert(decode(r,r,v));
 std::vector<uint8_t> b;append_route(b,v,2,2);assert(b.empty());
 append_route(b,v,1,0);assert(b.size()==168&&b[121]==18);
 puts("PASS: 100000 actual source matches, IPv6 prefix masks and Darwin route encodings; stale/invalid snapshots rejected");
}
