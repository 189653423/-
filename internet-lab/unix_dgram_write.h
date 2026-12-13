// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cerrno>
#include <sys/socket.h>
#include <sys/uio.h>
#include <unistd.h>

namespace idroid::unix_dgram_write {
// Match the existing Darwin local-datagram sendto/sendmsg behavior.
// A full AF_UNIX datagram receiver drops the send with ENOBUFS rather
// than blocking the sender. Do not change the open file description's flags.
inline bool is_local_datagram(int fd) {
  int type=0; socklen_t len=sizeof(type);
  if(getsockopt(fd,SOL_SOCKET,SO_TYPE,&type,&len)!=0 || type!=SOCK_DGRAM)return false;
  int domain=0; len=sizeof(domain);
  return getsockopt(fd,SOL_SOCKET,SO_DOMAIN,&domain,&len)==0 && domain==AF_UNIX;
}
inline ssize_t result(ssize_t n) {
  if(n<0 && (errno==EAGAIN || errno==EWOULDBLOCK))errno=ENOBUFS;
  return n;
}
inline ssize_t write(int fd,const void* bytes,size_t size) {
  if(!is_local_datagram(fd))return ::write(fd,bytes,size);
  return result(::send(fd,bytes,size,MSG_DONTWAIT|MSG_NOSIGNAL));
}
inline ssize_t writev(int fd,const iovec* vec,int count) {
  if(count<0 || !is_local_datagram(fd))return ::writev(fd,vec,count);
  msghdr msg{}; msg.msg_iov=const_cast<iovec*>(vec); msg.msg_iovlen=static_cast<size_t>(count);
  return result(::sendmsg(fd,&msg,MSG_DONTWAIT|MSG_NOSIGNAL));
}
}
