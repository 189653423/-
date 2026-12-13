// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/ioctl.h>
#include <cerrno>
namespace idroid::network_options {
inline int readable_bytes(int fd,int& count) {
  int result;
  do { result=ioctl(fd,FIONREAD,&count); } while(result<0&&errno==EINTR);
  return result;
}
inline int translate(int level,int opt) {
  switch(level) {
    case IPPROTO_IP:
      switch(opt){case 3:return IP_TOS;case 4:return IP_TTL;case 24:return IP_RECVTTL;case 27:return IP_RECVTOS;default:return -1;}
    case IPPROTO_IPV6:
      switch(opt){case 4:return IPV6_UNICAST_HOPS;case 27:return IPV6_V6ONLY;case 35:return IPV6_RECVTCLASS;case 36:return IPV6_TCLASS;case 37:return IPV6_RECVHOPLIMIT;default:return -1;}
    case IPPROTO_TCP:
      switch(opt){case 1:return TCP_NODELAY;case 0x10:return TCP_KEEPIDLE;
        case 0x101:return TCP_KEEPINTVL;case 0x102:return TCP_KEEPCNT;
        case 0x201:return TCP_NOTSENT_LOWAT;default:return -1;}
    default:return -1;
  }
}
}
