// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
namespace idroid::tcp_readiness {
// TCP_CLOSE on a fresh socket is distinct from a closed connection.
// Non-TCP sockets, listeners and accepted connections are unchanged.
inline bool fresh(int fd,bool attempted){
 if(attempted)return false;
 int protocol=0; socklen_t len=sizeof protocol;
 if(getsockopt(fd,SOL_SOCKET,SO_PROTOCOL,&protocol,&len)||protocol!=IPPROTO_TCP)return false;
 tcp_info info{};len=sizeof info;
 return !getsockopt(fd,IPPROTO_TCP,TCP_INFO,&info,&len)&&info.tcpi_state==TCP_CLOSE;
}
}
