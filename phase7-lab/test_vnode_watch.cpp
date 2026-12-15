#include "vnode_watch.h"
#include <cassert>
#include <cstdlib>
#include <fcntl.h>
#include <poll.h>
#include <string>
using namespace idroid::vnode_watch;
static uint32_t wait_notes(Watch& w,int target,uint32_t expected){
  uint32_t notes=0;
  for(int i=0;i<20&&(notes&expected)!=expected;++i){
    pollfd p{w.fd,POLLIN,0};int n=poll(&p,1,100);assert(n>=0);
    if(n){auto r=drain(w,target);assert(r.valid);notes|=r.notes;}
  }
  assert((notes&expected)==expected);return notes;
}
int main(){
  char tmp[]="/tmp/idroid-vnode-XXXXXX";assert(mkdtemp(tmp));
  std::string dir=tmp, name=dir+"/item", moved=dir+"/renamed", link=dir+"/link";
  int d=open(dir.c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC);assert(d>=0);
  Watch dw;assert(!open_watch(dw,d));
  int f=open(name.c_str(),O_CREAT|O_RDWR|O_CLOEXEC,0600);assert(f>=0);
  wait_notes(dw,d,Write);
  Watch w,other;assert(!open_watch(w,f));assert(!open_watch(other,f));
  assert(fcntl(w.fd,F_GETFD)&FD_CLOEXEC);assert(fcntl(w.fd,F_GETFL)&O_NONBLOCK);
  assert(write(f,"abc",3)==3);wait_notes(w,f,Write|Extend);wait_notes(other,f,Write|Extend);
  assert(!fchmod(f,0640));wait_notes(w,f,Attrib);
  assert(!::link(name.c_str(),link.c_str()));wait_notes(w,f,Link);
  assert(!rename(name.c_str(),moved.c_str()));wait_notes(w,f,Rename);
  assert(!unlink(link.c_str()));wait_notes(w,f,Link);
  assert(!unlink(moved.c_str()));wait_notes(w,f,Delete|Link);
  close_watch(other);close_watch(w);assert(w.fd==-1);
  assert(!open_watch(w,f));close(f);
  int replacement=open(dir.c_str(),O_RDONLY|O_DIRECTORY);assert(replacement>=0);
  assert(!drain(w,replacement).valid);close_watch(w);close(replacement);
  close_watch(dw);close(d);assert(!rmdir(dir.c_str()));
  int p[2];assert(!pipe(p));assert(open_watch(w,p[0])==EOPNOTSUPP);close(p[0]);close(p[1]);
  assert(open_watch(w,-1)==EBADF);
  puts("PASS: real Linux vnode write, extend, attrib, link, rename, delete, directory changes, duplicate watchers and stale fd rejection");
}
