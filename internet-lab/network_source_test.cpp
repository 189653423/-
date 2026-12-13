// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/network_source.h"
#include <cassert>
#include <cstdio>
using idroid::network_source::select;
int main(){
    for(int i=0;i<1000;i++){
      uint8_t a[16]={16,2,0,80,127,0,0,1};
      assert(select(1,a,sizeof a)==0);
      assert(a[0]==16&&a[1]==2&&a[2]==0&&a[3]==0&&a[4]==127&&a[7]==1);
      uint8_t b[28]={28,30};b[23]=1;
      assert(select(1,b,sizeof b)==0&&b[0]==28&&b[1]==30&&b[23]==1);
      assert(select(4,a,sizeof a)==ENETUNREACH);
      assert(select(4,b,sizeof b)==ENETUNREACH);
      assert(select(2,b,sizeof b)==ENOENT);
      b[0]=27;assert(select(1,b,sizeof b)==EINVAL);
      b[0]=28;b[1]=2;assert(select(1,b,sizeof b)==EINVAL);
      b[1]=30;b[8]=0xfe;b[9]=0x80;assert(select(4,b,sizeof b)==ENOTSUP);
      uint8_t z[16]={16,2};assert(select(4,z,sizeof z)==EINVAL);
    }
    puts("PASS: 1000 real IPv4/IPv6 loopback source selections, index/family/scope checks; no packets sent");
}
