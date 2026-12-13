// SPDX-License-Identifier: GPL-3.0-or-later
// Native Apple host test of the actual guest daemon's UDP encoder and XPC
// record construction, using a local deterministic resolver stub.
#include <sys/sysctl.h>
#include <stddef.h>
static int fixture_resolve(const char*,void*,size_t*,void*,size_t);
#define sysctlbyname fixture_resolve
#define main idroid_guest_dns_main
#include "guest/dns/idroid-dns.c"
#undef main
#undef sysctlbyname
#include <assert.h>

static int mode;
static unsigned calls;
static int fixture_resolve(const char* key,void* out,size_t* n,void* name,size_t name_len){
    assert(name && name_len);
    calls++;
    size_t width=!strcmp(key,"net.idroid.resolve4")?4:!strcmp(key,"net.idroid.resolve6")?16:0;
    assert(width);
    if(mode==1){errno=EIO;return -1;}
    if(mode==2){*n=0;return 0;}
    size_t count=mode==3?16:2;
    assert(*n>=width*count);
    uint8_t* p=out;
    for(size_t i=0;i<count;i++){
        memset(p+i*width,0,width);
        p[i*width]=width==4?192:32;
        p[i*width+1]=width==4?0:1;
        p[i*width+width-1]=(uint8_t)(i+1);
    }
    *n=width*count;return 0;
}
static void check_packet(int type,int scenario,int invalid,int busy){
    int rx=socket(AF_INET,SOCK_DGRAM,0),tx=socket(AF_INET,SOCK_DGRAM,0);
    assert(rx>=0&&tx>=0);
    struct sockaddr_in addr={.sin_len=sizeof addr,.sin_family=AF_INET,.sin_port=0,.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
    assert(bind(rx,(struct sockaddr*)&addr,sizeof addr)==0);
    socklen_t alen=sizeof addr;
    assert(getsockname(rx,(struct sockaddr*)&addr,&alen)==0);
    struct timeval tv={2,0};
    assert(setsockopt(rx,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv)==0);
    struct Query q={0};q.fd=tx;q.from_len=alen;
    memcpy(&q.from,&addr,alen);
    uint8_t *p=q.packet;
    p[0]=0x12;p[1]=0x34;p[2]=1;p[5]=1;
    size_t at=12;
    if(scenario==3){
        for(int i=0;i<3;i++){p[at++]=63;memset(p+at,'a'+i,63);at+=63;}
    }else{
        p[at++]=3;p[at++]='a';p[at++]=invalid?'.':'b';p[at++]='c';
    }
    p[at++]=0;p[at++]=0;p[at++]=(uint8_t)type;p[at++]=0;p[at++]=1;q.len=at;
    unsigned before=calls;mode=scenario;
    reply(&q,busy);
    uint8_t r[512];ssize_t n=recv(rx,r,sizeof r,0);
    assert(n>=12&&r[0]==0x12&&r[1]==0x34&&(r[2]&0x80));
    if(invalid){assert((r[3]&15)==1&&n==12&&calls==before);}
    else if(busy||scenario==1){assert((r[3]&15)==2&&r[7]==0);if(busy)assert(calls==before);}
    else {
        assert((r[3]&15)==0);
        unsigned count=scenario==2?0:scenario==3?16:2;
        size_t width=type==1?4:16,room=(sizeof r-at)/(12+width);
        assert(r[7]==(count>room?room:count));
        assert(!!(r[2]&2)==(count>room));
        assert((size_t)n==at+(12+width)*r[7]);
        for(unsigned i=0;i<r[7];i++){
            uint8_t *rr=r+at+i*(12+width);
            assert(rr[0]==0xc0&&rr[1]==12&&rr[3]==type&&rr[5]==1&&rr[11]==width);
            assert(rr[12]==(type==1?192:32)&&rr[11+width]==i+1);
        }
    }
    close(tx);close(rx);
}
int main(void){
    for(int type=1;type<=28;type+=27){
        for(int scenario=0;scenario<4;scenario++)check_packet(type,scenario,0,0);
        check_packet(type,0,1,0);check_packet(type,0,0,1);
    }
    xpc_object_t array=xpc_array_create(NULL,0);
    uint8_t addr[16]={32,1};
    add_record(array,"abc.",28,addr,0);
    add_record(array,"abc.",1,NULL,-65562);
    size_t n=0;
    xpc_object_t rr=xpc_array_get_value(array,0);
    assert(xpc_dictionary_get_data(rr,"rdata",&n)&&n==16);
    assert(xpc_dictionary_get_int64(xpc_array_get_value(array,1),"error")==-65562);
    xpc_release(array);
    struct Lease lease={0};lease.have6=1;lease.prefix6=64;
    assert(inet_pton(AF_INET6,"2001:db8::1",&lease.addr6)==1);
    assert(inet_pton(AF_INET6,"fe80::1",&lease.router6)==1);
    CFDictionaryRef v6=ipv6_dictionary(&lease);assert(v6);
    CFArrayRef prefixes=CFDictionaryGetValue(v6,CFSTR("PrefixLength"));
    int prefix=-1;assert(CFNumberGetValue(CFArrayGetValueAtIndex(prefixes,0),kCFNumberIntType,&prefix)&&prefix==64);
    assert(CFEqual(CFDictionaryGetValue(v6,CFSTR("Router")),CFSTR("fe80::1")));
    CFRelease(v6);
    memset(&lease.router6,0,16);v6=ipv6_dictionary(&lease);assert(v6&&!CFDictionaryContainsKey(v6,CFSTR("Router")));CFRelease(v6);
    struct in6_addr mask={0};
    for(int bits=0;bits<=128;bits++){
      memset(&mask,0,sizeof mask);
      for(int i=0;i<bits;i++)mask.s6_addr[i/8]|=1u<<(7-i%8);
      assert(prefix6(&mask)==bits);
    }
    mask.s6_addr[0]=0x7f;assert(prefix6(&mask)<0);
    uint8_t route[176]={0};struct RouteMessage msg={0};msg.msglen=sizeof route;msg.index=4;msg.flags=2;msg.addrs=7;
    memcpy(route,&msg,sizeof msg);
    route[92]=28;route[93]=AF_INET6;
    route[120]=28;route[121]=AF_INET6;route[128]=0xfe;route[129]=0x80;route[131]=4;route[143]=1;
    route[148]=28;route[149]=AF_INET6;
    struct in6_addr gw={0};assert(router6_from_table(route,sizeof route,4,&gw)==1);
    assert(gw.s6_addr[0]==0xfe&&gw.s6_addr[3]==0&&gw.s6_addr[15]==1);
    assert(router6_from_table(route,sizeof route-1,4,&gw)<0);
    assert(router6_from_table(route,sizeof route,5,&gw)==0);
    puts("PASS: actual IPv6 configd dictionary, all 129 prefixes, scoped gateway and malformed route table");
    puts("PASS: actual guest UDP A/AAAA encoder, TC, no data, malformed labels, overload, resolver failure and XPC record length/errors");
}
