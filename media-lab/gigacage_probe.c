// SPDX-License-Identifier: GPL-3.0-or-later
#include <sys/mman.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
#include <assert.h>
#include <errno.h>
int main(void){
 const size_t cage=16ull<<30,total=cage*2;
 // Same flags, size and protection as the observed native WebKit request.
 unsigned char *p=mmap(NULL,total,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANON,-1,0);
 if(p==MAP_FAILED){perror("32 GiB private anonymous mmap");return 1;}
 uintptr_t raw=(uintptr_t)p,aligned=(raw+cage-1)&~(cage-1);
 size_t left=aligned-raw,right=total-left-cage;
 if(left)assert(!munmap(p,left));
 if(right)assert(!munmap((void*)(aligned+cage),right));
 unsigned char *c=(unsigned char*)aligned;
 for(size_t i=0;i<cage;i+=1ull<<30){assert(c[i]==0);c[i]=(unsigned char)(i>>30)+1;}
 for(size_t i=0;i<cage;i+=1ull<<30)assert(c[i]==(unsigned char)(i>>30)+1);
 size_t page=(size_t)getpagesize();
 assert(!mprotect(c+cage-page,page,PROT_NONE));
 assert(!munmap(c,cage));
 puts("PASS actual 32 GiB virtual allocation, 16 GiB alignment, sparse pages, guard and release");
 puts("done");return 0;
}
