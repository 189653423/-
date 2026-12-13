// Android's wire format is independent of process bitness: BE32 presence,
// five BE32 addrinfo fields, native sockaddr and BE32 canonical length.
// Drain through the terminal marker even if the caller's buffer is full.
inline bool resolve_family(int fd, const char* query,size_t n,uint8_t* out,size_t cap,
                           size_t* length,Clock::time_point deadline,int family) {
  *length=0;
  size_t width=family==AF_INET?4:family==AF_INET6?16:0;
  if(!width)return false;
  if(!transfer(fd,const_cast<char*>(query),n,true,deadline))return false;
  char status[4];
  if(!transfer(fd,status,sizeof status,false,deadline))return false;
  if(memcmp(status,"222",4)){
    // Android SocketClient sends a BE32 length then native int32 EAI
    // value. Only a complete authoritative no-address answer is empty.
    // These are Android ABI constants, NOT glibc's negative EAI values.
    if(memcmp(status,"401",4))return false;
    uint32_t size;
    int32_t error;
    if(!transfer(fd,&size,4,false,deadline)||ntohl(size)!=4||
       !transfer(fd,&error,4,false,deadline))return false;
    return error==7||error==8; // EAI_NODATA / EAI_NONAME
  }
  size_t used=0;
  for(unsigned records=0;records<=256;++records){
    uint32_t present;
    if(!transfer(fd,&present,4,false,deadline))return false;
    if(!present){*length=used;return true;}
    if(ntohl(present)!=1||records==256)return false;
    uint32_t header[5],canon;
    sockaddr_storage addr{};
    size_t addrlen=family==AF_INET?sizeof(sockaddr_in):sizeof(sockaddr_in6);
    if(!transfer(fd,header,sizeof header,false,deadline)||ntohl(header[4])!=addrlen||
       !transfer(fd,&addr,addrlen,false,deadline)||addr.ss_family!=family||
       !transfer(fd,&canon,4,false,deadline)||canon)return false;
    if(used<=cap&&width<=cap-used){
      const void* p=family==AF_INET?(const void*)&reinterpret_cast<sockaddr_in*>(&addr)->sin_addr:
                                    (const void*)&reinterpret_cast<sockaddr_in6*>(&addr)->sin6_addr;
      memcpy(out+used,p,width);used+=width;
    }
  }
  return false;
}
inline bool resolve4(int fd,const char* query,size_t n,uint8_t* out,size_t cap,
                     size_t* length,Clock::time_point deadline) {
  return resolve_family(fd,query,n,out,cap,length,deadline,AF_INET);
}
} // namespace idroid::dns_proxy
