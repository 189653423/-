#pragma once
#include <cerrno>
#include <climits>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <sys/inotify.h>
#include <sys/stat.h>
#include <unistd.h>

namespace idroid::vnode_watch {
constexpr uint32_t Delete=1, Write=2, Extend=4, Attrib=8, Link=16, Rename=32, Revoke=64;
constexpr uint32_t Supported=Delete|Write|Extend|Attrib|Link|Rename|Revoke;
struct Watch {
  int fd=-1;
  int wd=-1;
  struct stat previous{};
};
inline bool same_inode(const struct stat& a,const struct stat& b) {
  return a.st_dev==b.st_dev && a.st_ino==b.st_ino && (a.st_mode&S_IFMT)==(b.st_mode&S_IFMT);
}
inline void close_watch(Watch& w) {
  if(w.fd>=0)close(w.fd);
  w.fd=-1;w.wd=-1;
}
// Watch an already-open regular file or directory, not a guest-provided pathname.
// This does not reopen the file or grant any new read/write access. Each watch
// has its own queue so an old watch descriptor can never alias a new knote.
inline int open_watch(Watch& w,int target) {
  if(w.fd>=0)return EALREADY;
  struct stat before{},after{};
  if(target<0 || fstat(target,&before))return target<0?EBADF:errno;
  if(!S_ISREG(before.st_mode)&&!S_ISDIR(before.st_mode))return EOPNOTSUPP;
  int fd=inotify_init1(IN_NONBLOCK|IN_CLOEXEC);
  if(fd<0)return errno;
  char path[64];
  std::snprintf(path,sizeof path,"/proc/self/fd/%d",target);
  int wd=inotify_add_watch(fd,path,IN_MODIFY|IN_ATTRIB|IN_CREATE|IN_DELETE|
      IN_MOVED_FROM|IN_MOVED_TO|IN_MOVE_SELF|IN_DELETE_SELF|IN_UNMOUNT);
  if(wd<0){int err=errno;close(fd);return err;}
  if(fstat(target,&after)){int err=errno;close(fd);return err;}
  if(!same_inode(before,after)){close(fd);return EBADF;}
  w.fd=fd;w.wd=wd;w.previous=before;return 0;
}
struct Result {uint32_t notes=0;bool valid=true;bool retired=false;bool overflow=false;};
inline Result drain(Watch& w,int target) {
  Result r{};
  if(w.fd<0){r.valid=false;return r;}
  struct stat current{};
  if(fstat(target,&current)||!same_inode(w.previous,current)){r.valid=false;return r;}
  alignas(inotify_event) unsigned char buf[4096];
  ssize_t n;
  do{n=read(w.fd,buf,sizeof buf);}while(n<0&&errno==EINTR);
  if(n<0){if(errno!=EAGAIN&&errno!=EWOULDBLOCK)r.valid=false;return r;}
  if(n==0){r.valid=false;return r;}
  for(size_t off=0;off<static_cast<size_t>(n);){
    if(static_cast<size_t>(n)-off<sizeof(inotify_event)){r.valid=false;return r;}
    inotify_event e{};std::memcpy(&e,buf+off,sizeof e);
    if(e.len>static_cast<size_t>(n)-off-sizeof e){r.valid=false;return r;}
    off+=sizeof e+e.len;
    if(e.mask&IN_Q_OVERFLOW){r.overflow=true;continue;}
    if(e.wd!=w.wd)continue;
    if(e.mask&IN_IGNORED){r.retired=true;continue;}
    if(e.mask&IN_UNMOUNT){r.notes|=Revoke;r.retired=true;}
    if(e.len){
      // Child metadata/content changes are not changes to this directory's
      // own vnode; creation/removal/renaming entries are directory writes.
      if(S_ISDIR(current.st_mode)&&(e.mask&(IN_CREATE|IN_DELETE|IN_MOVED_FROM|IN_MOVED_TO)))r.notes|=Write;
    }else{
      if(e.mask&IN_MODIFY)r.notes|=Write;
      if(e.mask&IN_ATTRIB)r.notes|=Attrib;
      if(e.mask&IN_MOVE_SELF)r.notes|=Rename;
      if(e.mask&IN_DELETE_SELF){r.notes|=Delete;r.retired=true;}
    }
  }
  // Read the inode again after draining. Linux emits IN_ATTRIB for an unlink
  // while a file descriptor still pins the inode. Never infer a rename from ctime.
  if(fstat(target,&current)||!same_inode(w.previous,current)){r.valid=false;r.notes=0;return r;}
  if(current.st_nlink!=w.previous.st_nlink){r.notes|=Link;if(!current.st_nlink)r.notes|=Delete;}
  if(S_ISREG(current.st_mode)&&current.st_size>w.previous.st_size)r.notes|=Extend|Write;
  if(r.overflow&&S_ISREG(current.st_mode)&&current.st_size!=w.previous.st_size)r.notes|=Write;
  w.previous=current;return r;
}
}
