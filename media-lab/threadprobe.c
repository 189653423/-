// SPDX-License-Identifier: GPL-3.0-or-later
#include <mach/mach.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
static _Atomic uint64_t worker_id;
static _Atomic int release_worker;
static void *worker(void *unused){
 (void)unused;
 uint64_t id=0;if(pthread_threadid_np(NULL,&id))return (void*)1;
 atomic_store(&worker_id,id);
 while(!atomic_load(&release_worker))usleep(1000);
 return NULL;
}
int main(void){
 for(int i=0;i<100;i++){
  atomic_store(&worker_id,0);atomic_store(&release_worker,0);
  pthread_t t;if(pthread_create(&t,NULL,worker,NULL))return 1;
  thread_t port=pthread_mach_thread_np(t);
  thread_identifier_info_data_t ident={0};mach_msg_type_number_t n=THREAD_IDENTIFIER_INFO_COUNT;
  kern_return_t k=thread_info(port,THREAD_IDENTIFIER_INFO,(thread_info_t)&ident,&n);
  if(k||n!=THREAD_IDENTIFIER_INFO_COUNT||!ident.thread_id||!ident.thread_handle){
   fprintf(stderr,"identifier result %d count %u id %llu handle %llu\n",k,n,ident.thread_id,ident.thread_handle);return 1;
  }
  thread_basic_info_data_t basic={0};n=THREAD_BASIC_INFO_COUNT;
  if(thread_info(port,THREAD_BASIC_INFO,(thread_info_t)&basic,&n)||n!=THREAD_BASIC_INFO_COUNT||basic.run_state<1||basic.run_state>5)return 1;
  int32_t scheduling[5]={0};n=5;
  if(thread_info(port,10,(thread_info_t)scheduling,&n)||n!=5||scheduling[0]<scheduling[1]||scheduling[1]!=scheduling[2]||scheduling[3]!=0||scheduling[4]!=-1)return 1;
  n=4;
  if(thread_info(port,10,(thread_info_t)scheduling,&n)!=KERN_INVALID_ARGUMENT)return 1;
  n=1;
  if(thread_info(port,THREAD_IDENTIFIER_INFO,(thread_info_t)&ident,&n)==KERN_SUCCESS)return 1;
  for(int wait=0;wait<1000&&!atomic_load(&worker_id);wait++)usleep(1000);
  if(ident.thread_id!=atomic_load(&worker_id))return 1;
  atomic_store(&release_worker,1);void *status=NULL;
  if(pthread_join(t,&status)||status)return 1;
 }
 puts("100 live pthread identities, accounting and timeshare policy verified");puts("done");return 0;
}
