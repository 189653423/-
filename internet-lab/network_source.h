// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace idroid::network_source {
inline bool loopback(const sockaddr_storage& a){
    if(a.ss_family==AF_INET)
      return (ntohl(reinterpret_cast<const sockaddr_in&>(a).sin_addr.s_addr)>>24)==127;
    if(a.ss_family==AF_INET6){
      const auto& ip=reinterpret_cast<const sockaddr_in6&>(a).sin6_addr;
      return IN6_IS_ADDR_LOOPBACK(&ip)||(IN6_IS_ADDR_V4MAPPED(&ip)&&ip.s6_addr[12]==127);
    }
    return false;
}
// Darwin sockaddr -> native sockaddr -> real selected source -> Darwin.
// Only the two exposed guest interfaces exist. No external traffic leaves
// a UDP socket used only to connect and read its local address.
inline int select(uint32_t index,uint8_t* bytes,size_t size){
    if(index!=1&&index!=4)return ENOENT;
    if((size!=16&&size!=28)||bytes[0]!=size)return EINVAL;
    int family=bytes[1]==2&&size==16?AF_INET:bytes[1]==30&&size==28?AF_INET6:AF_UNSPEC;
    if(family==AF_UNSPEC)return EINVAL;
    sockaddr_storage dst{},src{};
    memcpy(&dst,bytes,size);
    dst.ss_family=family;
    if(family==AF_INET){
      auto& a=reinterpret_cast<sockaddr_in&>(dst);
      if(!a.sin_addr.s_addr)return EINVAL;
      if(!a.sin_port)a.sin_port=htons(9);
    }else{
      auto& a=reinterpret_cast<sockaddr_in6&>(dst);
      // A guest scope index is not a Linux interface index. Do not select
      // or leak the wrong scoped route until that mapping is implemented.
      if(a.sin6_scope_id||IN6_IS_ADDR_LINKLOCAL(&a.sin6_addr))return ENOTSUP;
      if(IN6_IS_ADDR_UNSPECIFIED(&a.sin6_addr))return EINVAL;
      if(!a.sin6_port)a.sin6_port=htons(9);
    }
    if(loopback(dst)!=(index==1))return ENETUNREACH;
    int fd=socket(family,SOCK_DGRAM|SOCK_CLOEXEC,0);
    if(fd<0)return errno;
    socklen_t len=sizeof src;
    int error=0;
    if(connect(fd,reinterpret_cast<sockaddr*>(&dst),size)||
       getsockname(fd,reinterpret_cast<sockaddr*>(&src),&len))error=errno;
    close(fd);
    if(error)return error;
    if(len!=size||src.ss_family!=family||loopback(src)!=(index==1))return ENETUNREACH;
    if(family==AF_INET){
      auto& a=reinterpret_cast<sockaddr_in&>(src);a.sin_port=0;
      if(!a.sin_addr.s_addr)return ENETUNREACH;
    }else{
      auto& a=reinterpret_cast<sockaddr_in6&>(src);a.sin6_port=0;a.sin6_flowinfo=0;
      if(a.sin6_scope_id||IN6_IS_ADDR_UNSPECIFIED(&a.sin6_addr)||
         IN6_IS_ADDR_LINKLOCAL(&a.sin6_addr))return ENETUNREACH;
    }
    memcpy(bytes,&src,size);bytes[0]=uint8_t(size);bytes[1]=family==AF_INET?2:30;
    return 0;
}
}
