// SPDX-License-Identifier: GPL-3.0-or-later
#include "unix_dgram_write.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <sys/un.h>
#include <sys/stat.h>
#include <netinet/in.h>
using idroid::unix_dgram_write::is_local_datagram;
namespace d=idroid::unix_dgram_write;
int main(){
  alarm(15);
  char dir[]="/tmp/idroid-dgram-XXXXXX";assert(mkdtemp(dir));
  sockaddr_un addr{};addr.sun_family=AF_UNIX;snprintf(addr.sun_path,sizeof addr.sun_path,"%s/socket",dir);
  int rx=socket(AF_UNIX,SOCK_DGRAM|SOCK_CLOEXEC,0),tx=socket(AF_UNIX,SOCK_DGRAM|SOCK_CLOEXEC,0);
  assert(rx>=0&&tx>=0);assert(!bind(rx,reinterpret_cast<sockaddr*>(&addr),sizeof addr));
  assert(!connect(tx,reinterpret_cast<sockaddr*>(&addr),sizeof addr));int alias=dup(tx);assert(alias>=0);
  assert(is_local_datagram(tx)&&is_local_datagram(alias));
  char payload[]="payload",out[64]{};iovec v[]={{payload,3},{payload+3,4}};
  for(int n=0;n<100;n++){
    int filled=0;while(send(tx,payload,7,MSG_DONTWAIT)==7){assert(++filled<10000);}
    assert(errno==EAGAIN&&filled>0);int before=fcntl(tx,F_GETFL);assert(before>=0&&!(before&O_NONBLOCK));
    assert(d::write(tx,payload,7)==-1&&errno==ENOBUFS);
    assert(d::writev(alias,v,2)==-1&&errno==ENOBUFS);
    assert(fcntl(tx,F_GETFL)==before&&fcntl(alias,F_GETFL)==before);
    for(int k=0;k<filled;k++)assert(recv(rx,out,sizeof out,MSG_DONTWAIT)==7&&!memcmp(out,payload,7));
    assert(recv(rx,out,sizeof out,MSG_DONTWAIT)==-1&&errno==EAGAIN);
    assert(d::write(tx,payload,7)==7);assert(recv(rx,out,sizeof out,0)==7&&!memcmp(out,payload,7));
    assert(d::writev(alias,v,2)==7);assert(recv(rx,out,sizeof out,0)==7&&!memcmp(out,payload,7));
  }
  close(alias);close(tx);close(rx);unlink(addr.sun_path);rmdir(dir);
  // Preserve ordinary file and pipe semantics and byte ordering.
  char name[]="/tmp/idroid-write-XXXXXX";int file=mkstemp(name);assert(file>=0);unlink(name);
  assert(!is_local_datagram(file));assert(d::write(file,payload,7)==7);assert(d::writev(file,v,2)==7);
  assert(lseek(file,0,SEEK_SET)==0);assert(read(file,out,14)==14&&!memcmp(out,"payloadpayload",14));close(file);
  int p[2];assert(!pipe(p));assert(!is_local_datagram(p[1]));assert(d::write(p[1],payload,7)==7);assert(d::writev(p[1],v,2)==7);assert(read(p[0],out,14)==14&&!memcmp(out,"payloadpayload",14));close(p[0]);close(p[1]);
  // A nonblocking stream still reports EAGAIN, not ENOBUFS.
  int stream[2];assert(!socketpair(AF_UNIX,SOCK_STREAM|SOCK_NONBLOCK,0,stream));assert(!is_local_datagram(stream[0]));
  int filled=0;while(d::write(stream[0],payload,7)>0)assert(++filled<100000);assert(errno==EAGAIN&&filled>0);
  assert(d::writev(stream[0],v,2)==-1&&errno==EAGAIN);close(stream[0]);close(stream[1]);
  int udp=socket(AF_INET,SOCK_DGRAM,0);assert(udp>=0&&!is_local_datagram(udp));close(udp);
  assert(d::write(-1,payload,7)==-1&&errno==EBADF);assert(d::writev(-1,v,2)==-1&&errno==EBADF);
  puts("PASS: 100 real AF_UNIX queue saturation/recovery cycles, 200 ENOBUFS results, no flag changes; file/pipe/stream/UDP/invalid-fd behavior preserved");
}
