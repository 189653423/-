#pragma once
#include "vnode_watch.h"
#include <cstddef>
#include <fcntl.h>

namespace idroid::vnode_watch {
// External serialization required. A single level-triggered inotify fd
// serves all subscriptions in one process. Slots are owned by knotes.
template<size_t Max> class Shared {
  struct Slot { int wd=0; int target=0; struct stat previous{}; bool terminal=false; };
  Slot slots_[Max]{};
  size_t end_=0;
  int fd_=-1;
  static constexpr uint32_t mask=IN_MODIFY|IN_ATTRIB|IN_CREATE|IN_DELETE|
      IN_MOVED_FROM|IN_MOVED_TO|IN_MOVE_SELF|IN_DELETE_SELF|IN_UNMOUNT;
  void trim(){while(end_ && !slots_[end_-1].wd)--end_;}
  template<class Emit> void invalidate(int err,Emit emit) {
    for(size_t i=0;i<end_;++i)if(slots_[i].wd){
      slots_[i].wd=0;emit(i,0u,err);
    }
    end_=0;
    if(fd_>=0)close(fd_);
    fd_=-1;
  }
public:
  int fd() const {return fd_;}
  bool contains(size_t i) const {return i<end_ && slots_[i].wd!=0;}
  int start(){
    if(fd_>=0)return 0;
    fd_=inotify_init1(IN_NONBLOCK|IN_CLOEXEC);
    return fd_<0?errno:0;
  }
  // Child must close its copy without removing parent's watches.
  void reset(){
    if(fd_>=0)close(fd_);
    fd_=-1;
    for(size_t i=0;i<end_;++i)slots_[i].wd=0;
    end_=0;
  }
  void remove(size_t i){
    if(!contains(i))return;
    int wd=slots_[i].wd;slots_[i].wd=0;trim();
    for(size_t j=0;j<end_;++j)if(slots_[j].wd==wd)return;
    if(fd_>=0)(void)inotify_rm_watch(fd_,wd);
  }
  int add(size_t i,int target){
    if(i>=Max || contains(i))return EINVAL;
    if(fd_<0)return EBADF;
    struct stat before{},after{};
    if(target<0 || fstat(target,&before))return target<0?EBADF:errno;
    if(!S_ISREG(before.st_mode)&&!S_ISDIR(before.st_mode))return EOPNOTSUPP;
    char path[64];std::snprintf(path,sizeof path,"/proc/self/fd/%d",target);
    int wd=inotify_add_watch(fd_,path,mask);
    if(wd<0)return errno;
    if(fstat(target,&after)||!same_inode(before,after)){
      bool shared=false;
      for(size_t j=0;j<end_;++j)if(slots_[j].wd==wd)shared=true;
      if(!shared)(void)inotify_rm_watch(fd_,wd);
      return EBADF;
    }
    slots_[i]={wd,target,before,false};
    if(end_<i+1)end_=i+1;
    return 0;
  }
  // Drain a bounded batch. Loss cannot be reconstructed: report EOVERFLOW
  // to subscribers and retire the queue rather than inventing vnode events.
  // Emit must not modify this Shared instance.
  template<class Emit> void drain(Emit emit){
    if(fd_<0)return;
    alignas(inotify_event) unsigned char buf[8192];
    ssize_t n;
    do{n=read(fd_,buf,sizeof buf);}while(n<0&&errno==EINTR);
    if(n<0){if(errno!=EAGAIN&&errno!=EWOULDBLOCK)invalidate(errno,emit);return;}
    if(!n){invalidate(EIO,emit);return;}
    for(size_t off=0;off<static_cast<size_t>(n);){
      if(static_cast<size_t>(n)-off<sizeof(inotify_event)){invalidate(EIO,emit);return;}
      inotify_event e{};std::memcpy(&e,buf+off,sizeof e);
      if(e.len>static_cast<size_t>(n)-off-sizeof e){invalidate(EIO,emit);return;}
      off+=sizeof e+e.len;
      if(e.mask&IN_Q_OVERFLOW){invalidate(EOVERFLOW,emit);return;}
      for(size_t i=0;i<end_;++i){
        Slot& s=slots_[i];
        if(!s.wd||s.wd!=e.wd)continue;
        struct stat st{};
        if(fstat(s.target,&st)||!same_inode(s.previous,st)){
          remove(i);emit(i,0u,EBADF);continue;
        }
        uint32_t notes=0;
        if(e.mask&IN_UNMOUNT)notes|=Revoke;
        if(e.len){
          if(S_ISDIR(st.st_mode)&&(e.mask&(IN_CREATE|IN_DELETE|IN_MOVED_FROM|IN_MOVED_TO)))notes|=Write;
        }else{
          if(e.mask&IN_MODIFY)notes|=Write;
          if(e.mask&IN_ATTRIB)notes|=Attrib;
          if(e.mask&IN_MOVE_SELF)notes|=Rename;
          if(e.mask&IN_DELETE_SELF)notes|=Delete;
        }
        if(st.st_nlink!=s.previous.st_nlink){notes|=Link;if(!st.st_nlink)notes|=Delete;}
        if(S_ISREG(st.st_mode)&&st.st_size>s.previous.st_size)notes|=Extend|Write;
        s.previous=st;
        // IN_IGNORED means the kernel removed this inode watch. Never attach
        // a new subscription to a retired watch without a fresh add.
        if(notes&(Delete|Revoke))s.terminal=true;
        if(e.mask&IN_IGNORED){s.wd=0;if(notes||!s.terminal)emit(i,notes,s.terminal?0:ESTALE);}
        else if(notes)emit(i,notes,0);
      }
      trim();
    }
  }
};
}
