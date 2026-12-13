// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/dns_proxy.h"
#include <cassert>
#include <cstdio>
#include <vector>
#include <thread>
#include <unistd.h>
using namespace idroid::dns_proxy;
static void record(std::vector<uint8_t>& b,int family,unsigned id){
    uint32_t one=htonl(1),header[5]={0,htonl(family),htonl(SOCK_STREAM),htonl(IPPROTO_TCP),0},zero=0;
    sockaddr_storage sa{};
    sa.ss_family=family;
    size_t size=family==AF_INET?sizeof(sockaddr_in):sizeof(sockaddr_in6);
    header[4]=htonl(size);
    if(family==AF_INET)reinterpret_cast<sockaddr_in*>(&sa)->sin_addr.s_addr=htonl(0xc0000200u+id);
    else {auto& a=reinterpret_cast<sockaddr_in6*>(&sa)->sin6_addr;a.s6_addr[0]=0x20;a.s6_addr[1]=1;a.s6_addr[15]=id;}
    auto add=[&](void* p,size_t n){auto s=static_cast<uint8_t*>(p);b.insert(b.end(),s,s+n);};
    add(&one,4);add(header,sizeof header);add(&sa,size);add(&zero,4);
}
static void run(int family,std::vector<uint8_t> b,size_t cap,bool expected,size_t n){
    int fd[2];assert(socketpair(AF_UNIX,SOCK_STREAM,0,fd)==0);
    std::thread server([&]{char cmd[2];assert(recv(fd[1],cmd,2,MSG_WAITALL)==2);
        for(uint8_t v:b)if(send(fd[1],&v,1,MSG_NOSIGNAL)!=1)break;
        close(fd[1]);});
    uint8_t out[64]{};size_t len=999;
    bool ok=resolve_family(fd[0],"q",2,out,cap,&len,Clock::now()+std::chrono::seconds(3),family);
    assert(ok==expected&&len==n);
    if(len&&family!=AF_UNSPEC)assert(out[0]==(family==AF_INET?192:32));
    if(len&&family==AF_UNSPEC){
      assert(len%20==0);
      for(size_t i=0;i<len;i+=20){
        assert((out[i]==4&&out[i+4]==192)||(out[i]==6&&out[i+4]==32));
        assert(out[i+1]==0&&out[i+2]==0&&out[i+3]==0);
      }
    }
    close(fd[0]);server.join();
}
int main(){
    for(int f:{AF_INET,AF_INET6}){
        size_t w=f==AF_INET?4:16;
        std::vector<uint8_t> b={'2','2','2',0};
        record(b,f,1);record(b,f,2);b.insert(b.end(),4,0);
        run(f,b,64,true,2*w);
        run(f,b,w,true,w);
        run(f,b,w-1,true,0);
        auto bad=b;bad.pop_back();run(f,bad,w,false,0);
        bad=b;bad[7]=2;run(f,bad,64,false,0);
        bad=b;bad.resize(26);run(f,bad,64,false,0);
    }
    for(int f:{AF_INET,AF_INET6}){
        for(int32_t e:{2,4,7,8,11,0}){
            std::vector<uint8_t> b={'4','0','1',0,0,0,0,4};
            auto p=reinterpret_cast<uint8_t*>(&e);b.insert(b.end(),p,p+4);
            run(f,b,64,e==7||e==8,0);
        }
        run(f,{'4','0','1',0},64,false,0);
        run(f,{'4','0','1',0,0,0,0,4,7},64,false,0);
    }
    std::vector<uint8_t> mixed={'2','2','2',0};
    record(mixed,AF_INET6,1);record(mixed,AF_INET,2);record(mixed,AF_INET6,3);
    mixed.insert(mixed.end(),4,0);
    run(AF_UNSPEC,mixed,64,true,60);
    run(AF_UNSPEC,mixed,40,true,40);
    mixed.pop_back();run(AF_UNSPEC,mixed,40,false,0);
    puts("PASS: IPv4/IPv6 and combined fragmented transport, terminal validation and typed negative answers (31 scenarios)");
}
