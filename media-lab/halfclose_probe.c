// SPDX-License-Identifier: GPL-3.0-or-later
#include <sys/socket.h>
#include <sys/event.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <assert.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>
int main(void){
 enum { sock_filter=-13, connected=0x800, disconnected=0x1000, read_closed=2 };
 for(int i=0;i<20;i++){
  int l=socket(AF_INET,SOCK_STREAM,0),c=socket(AF_INET,SOCK_STREAM,0);
  assert(l>=0&&c>=0);
  struct sockaddr_in a={.sin_len=sizeof a,.sin_family=AF_INET,.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
  socklen_t len=sizeof a;
  assert(!bind(l,(struct sockaddr*)&a,len)&&!listen(l,1)&&!getsockname(l,(struct sockaddr*)&a,&len));
  int k=kqueue();assert(k>=0);
  struct kevent64_s ev={.ident=c,.filter=sock_filter,.flags=EV_ADD|EV_CLEAR,.fflags=connected|disconnected|read_closed};
  assert(!kevent64(k,&ev,1,NULL,0,0,NULL));
  assert(!connect(c,(struct sockaddr*)&a,len));
  int p=accept(l,NULL,NULL);assert(p>=0);
  struct timespec wait={2,0},quiet={0,50000000};
  assert(kevent64(k,NULL,0,&ev,1,0,&wait)==1&&(ev.fflags&connected)&&!(ev.fflags&disconnected));
  assert(send(p,"payload",7,0)==7&&!shutdown(p,SHUT_WR));
  assert(kevent64(k,NULL,0,&ev,1,0,&wait)==1&&(ev.fflags&read_closed)&&!(ev.fflags&disconnected));
  char b[8]={0};assert(recv(c,b,7,MSG_WAITALL)==7&&!memcmp(b,"payload",7));
  assert(recv(c,b,1,0)==0&&send(c,"x",1,0)==1&&recv(p,b,1,0)==1&&b[0]=='x');
  assert(kevent64(k,NULL,0,&ev,1,0,&quiet)==0);
  assert(!shutdown(c,SHUT_WR));
  assert(kevent64(k,NULL,0,&ev,1,0,&wait)==1&&(ev.fflags&disconnected));
  close(k);close(p);close(c);close(l);
 }
 puts("PASS 20 native TCP FIN events, data drain, opposite-direction send and genuine disconnect");
 puts("done");return 0;
}
