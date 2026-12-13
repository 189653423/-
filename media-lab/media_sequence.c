// SPDX-License-Identifier: GPL-3.0-or-later
// Run independent real guest decoders serially in the same launchd
// bootstrap. A crashing/blocked videocodecd client cannot race the
// other session, and no fabricated result can satisfy the gate.
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
static int run(const char *binary,const char *file,const char *mode,const char *log){
 posix_spawn_file_actions_t actions;
 int error=posix_spawn_file_actions_init(&actions);
 if(error)return error;
 error=posix_spawn_file_actions_addopen(&actions,STDOUT_FILENO,log,O_WRONLY|O_CREAT|O_TRUNC,0644);
 if(!error)error=posix_spawn_file_actions_adddup2(&actions,STDOUT_FILENO,STDERR_FILENO);
 pid_t pid=0;
 char *argv[]={(char*)binary,(char*)file,(char*)mode,NULL};
 if(!error)error=posix_spawn(&pid,binary,&actions,NULL,argv,environ);
 posix_spawn_file_actions_destroy(&actions);
 if(error){printf("spawn %s: %d\n",binary,error);return 1;}
 for(int i=0;i<90;i++){
  int status=0;pid_t got=waitpid(pid,&status,WNOHANG);
  if(got==pid){printf("%s %s exit=%d\n",binary,mode,status);return !WIFEXITED(status)||WEXITSTATUS(status)!=0;}
  if(got<0&&errno!=EINTR){perror("waitpid");return 1;}
  sleep(1);
 }
 fprintf(stderr,"%s %s timeout\n",binary,mode);
 kill(pid,SIGKILL);
 int status=0;while(waitpid(pid,&status,0)<0&&errno==EINTR){}
 return 1;
}
int main(int argc,char **argv){
 setvbuf(stdout,NULL,_IONBF,0);
 if(argc==2&&!strcmp(argv[1],"mp4-only")){
  int result=run("/usr/local/bin/decodeprobe","/usr/local/share/idroid-media/clip.mp4","boot","/private/var/tmp/fast-mp4.log");
  printf("fast-result=%d\n",result);return result;
 }
 if(argc!=1)return 2;
 // Preserve both mandatory default-native tests. Software-only
 // diagnostics have already passed and are not repeated on every boot.
 int raw=run("/usr/local/bin/rawdecode","/usr/local/share/idroid-media/clip.idh","boot","/private/var/tmp/raw-boot.log");
 sleep(3);
 int mp4=run("/usr/local/bin/decodeprobe","/usr/local/share/idroid-media/clip.mp4","boot","/private/var/tmp/decode-boot.log");
 printf("native raw=%d native mp4=%d\n",raw,mp4);
 if(raw||mp4)return 1;
 puts("done");return 0;
}
