// SPDX-License-Identifier: GPL-3.0-or-later
// Real Darwin write/writev behavior on a saturated local datagram receiver.
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/uio.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define CHECK(x) do { if(!(x)){fprintf(stderr,"line %d errno=%d\n",__LINE__,errno);return 1;} } while(0)
int main(void){
  struct sockaddr_un a={0};
  a.sun_len=sizeof a; a.sun_family=AF_UNIX;
  snprintf(a.sun_path,sizeof a.sun_path,"/private/var/tmp/idroid-dgram-%d",getpid());
  unlink(a.sun_path);
  int rx=socket(AF_UNIX,SOCK_DGRAM,0),tx=socket(AF_UNIX,SOCK_DGRAM,0);
  CHECK(rx>=0&&tx>=0);
  CHECK(bind(rx,(struct sockaddr*)&a,sizeof a)==0);
  CHECK(connect(tx,(struct sockaddr*)&a,sizeof a)==0);
  int alias=dup(tx);CHECK(alias>=0);
  char data[]="payload",out[32];struct iovec v[2]={{data,3},{data+3,4}};
  for(int i=0;i<20;i++){
    int filled=0;
    while(send(tx,data,7,MSG_DONTWAIT)==7){CHECK(++filled<10000);}
    CHECK(errno==ENOBUFS&&filled>0);
    int flags=fcntl(tx,F_GETFL);CHECK(flags>=0&&!(flags&O_NONBLOCK));
    CHECK(write(tx,data,7)==-1&&errno==ENOBUFS);
    CHECK(writev(alias,v,2)==-1&&errno==ENOBUFS);
    CHECK(fcntl(tx,F_GETFL)==flags&&fcntl(alias,F_GETFL)==flags);
    for(int j=0;j<filled;j++){CHECK(recv(rx,out,sizeof out,MSG_DONTWAIT)==7);CHECK(memcmp(out,data,7)==0);}
    CHECK(write(tx,data,7)==7);CHECK(recv(rx,out,sizeof out,MSG_DONTWAIT)==7);CHECK(memcmp(out,data,7)==0);
    CHECK(writev(alias,v,2)==7);CHECK(recv(rx,out,sizeof out,MSG_DONTWAIT)==7);CHECK(memcmp(out,data,7)==0);
  }
  close(alias);close(tx);close(rx);unlink(a.sun_path);
  puts("20 native local-datagram saturation/recovery cycles; 40 ENOBUFS results");
  puts("done");return 0;
}
