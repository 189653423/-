#include "vnode_shared.h"
#include <cassert>
#include <cstdlib>
#include <fcntl.h>
#include <poll.h>
#include <string>
#include <array>
#include <sys/wait.h>
using namespace idroid::vnode_watch;
int main(){
  constexpr size_t N=1024;
  Shared<N+2> q;
  std::array<uint32_t,N+2> notes{};
  std::array<int,N+2> errors{};
  auto emit=[&](size_t i,uint32_t n,int e){assert(i<notes.size());notes[i]|=n;if(e)errors[i]=e;};
  auto wait=[&](size_t i,uint32_t expected){
    for(int k=0;k<40&&(notes[i]&expected)!=expected;++k){
      pollfd p{q.fd(),POLLIN,0};int n=poll(&p,1,100);assert(n>=0);
      if(n)q.drain(emit);
    }
    assert((notes[i]&expected)==expected&&!errors[i]);
  };
  char tmp[]="/tmp/idroid-vnode-shared-XXXXXX";assert(mkdtemp(tmp));
  std::string dir=tmp,name=dir+"/file",renamed=dir+"/renamed";
  int d=open(dir.c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC);assert(d>=0);
  assert(!q.start());const int queue=q.fd();
  assert(fcntl(queue,F_GETFD)&FD_CLOEXEC);
  assert(!q.add(N,d));
  int f=open(name.c_str(),O_CREAT|O_RDWR|O_CLOEXEC,0600);assert(f>=0);
  wait(N,Write);
  for(size_t i=0;i<N;++i)assert(!q.add(i,f));
  assert(q.fd()==queue && q.add(0,f)==EINVAL);
  assert(write(f,"abc",3)==3);wait(0,Write|Extend);
  for(size_t i=0;i<N;++i)assert((notes[i]&(Write|Extend))==(Write|Extend)&&!errors[i]);
  // One removal must not remove the shared inode watch.
  for(size_t i=1;i<N;++i)q.remove(i);
  notes[0]=0;
  assert(!fchmod(f,0640));wait(0,Attrib);
  // A forked child can discard its own inherited instance, not the parent's.
  pid_t child=fork();assert(child>=0);
  if(!child){q.reset();assert(q.fd()==-1);_exit(0);}
  int status=0;assert(waitpid(child,&status,0)==child&&WIFEXITED(status)&&WEXITSTATUS(status)==0);
  notes[0]=0;assert(!rename(name.c_str(),renamed.c_str()));wait(0,Rename);
  notes[0]=0;assert(!unlink(renamed.c_str()));wait(0,Delete|Link);
  // Descriptor identity changes are reported, not forwarded as new-file events.
  assert(!q.add(1,f));assert(write(f,"d",1)==1);
  close(f);assert(dup2(d,f)==f);
  for(int k=0;k<20&&!errors[1];++k){q.drain(emit);usleep(1000);}
  assert(errors[1]==EBADF&&!q.contains(1));close(f);
  q.remove(0);q.remove(N);
  assert(q.fd()==queue);
  // Repeated subscription removal / re-add does not leak instances.
  for(int k=0;k<4096;++k){q.drain(emit);assert(!q.add(0,d));q.remove(0);}
  q.reset();assert(q.fd()==-1&&!q.contains(0));
  close(d);assert(!rmdir(dir.c_str()));
  puts("PASS: shared vnode queue, 1024 subscriptions, 4096 attach/remove cycles, parent fork survival, stale fd rejection");
}
