// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <sched.h>
#include <cerrno>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>
#include <algorithm>
namespace idroid::thread_accounting {
struct Basic {
 int32_t user_seconds,user_microseconds,system_seconds,system_microseconds;
 int32_t cpu_usage,policy,run_state,flags,suspend_count,sleep_time;
};
static_assert(sizeof(Basic)==40);
struct Timeshare { int32_t max_priority,base_priority,cur_priority,depressed,depress_priority; };
static_assert(sizeof(Timeshare)==20);
// Darwin's conventional user base priority is 31; Linux nice is -20..19.
// The conversion preserves relative priority and reads the actual host thread.
// Linux CFS does not expose XNU's dynamic boosts or depression state.
inline int read_timeshare(int tid,Timeshare& out){
 if(tid<=0)return 4;
 int policy=sched_getscheduler(tid);
 if(policy<0)return 5;
 if(policy!=SCHED_OTHER&&policy!=SCHED_BATCH&&policy!=SCHED_IDLE)return 28;
 errno=0;int nice=getpriority(PRIO_PROCESS,static_cast<id_t>(tid));
 if(errno)return 5;
 if(nice<-20||nice>19)return 5;
 int priority=31-nice;
 out={51,priority,priority,0,-1};
 return 0;
}
// Linux task accounting supplies real per-thread times. cpu_usage is
// the measured lifetime mean (XNU uses a decaying recent average).
inline bool read_basic(int tid,int suspends,Basic& out){
 if(tid<=0)return false;
 char path[80],buf[4096];
 std::snprintf(path,sizeof path,"/proc/self/task/%d/stat",tid);
 int fd=open(path,O_RDONLY|O_CLOEXEC);
 if(fd<0)return false;
 ssize_t n=read(fd,buf,sizeof buf-1);close(fd);
 if(n<=0)return false;
 buf[n]=0;
 char* p=std::strrchr(buf,')');
 if(!p||p[1]!=' '||!p[2]||p[3]!=' ')return false;
 char state=p[2];p+=4;
 uint64_t u=0,s=0,start=0;
 for(int field=4;field<=22;field++){
  char* end=nullptr;unsigned long long v=std::strtoull(p,&end,10);
  if(end==p)return false;
  if(field==14)u=v;
  if(field==15)s=v;
  if(field==22)start=v;
  p=end;
 }
 long hz=sysconf(_SC_CLK_TCK);
 if(hz<=0)return false;
 int sched=sched_getscheduler(tid);
 if(sched<0)return false;
 timespec now{};
 if(clock_gettime(CLOCK_BOOTTIME,&now))return false;
 auto seconds=[&](uint64_t ticks){return static_cast<int32_t>(std::min<uint64_t>(ticks/hz,INT32_MAX));};
 auto micros=[&](uint64_t ticks){return static_cast<int32_t>((ticks%hz)*1000000/hz);};
 out={};
 out.user_seconds=seconds(u);out.user_microseconds=micros(u);
 out.system_seconds=seconds(s);out.system_microseconds=micros(s);
 double elapsed=double(now.tv_sec)+double(now.tv_nsec)/1e9-double(start)/hz;
 if(elapsed>0)out.cpu_usage=static_cast<int32_t>(std::clamp((double(u)+double(s))/hz/elapsed*1000.,0.,1000.));
 out.policy=sched==SCHED_FIFO?4:sched==SCHED_RR?2:1;
 out.run_state=suspends>0||state=='T'||state=='t'?2:state=='R'?1:state=='D'?4:state=='Z'||state=='X'?5:3;
 out.suspend_count=suspends;
 // Linux has no equivalent user-thread swapped/idle flag or XNU sleep_time.
 return true;
}
}
