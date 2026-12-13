// Android's wire format is independent of process bitness: BE32 presence,
// five BE32 addrinfo fields, native sockaddr and BE32 canonical length.
// Drain through the terminal marker even if the caller's buffer is full.
inline bool resolve_family(int fd, const char* query,size_t n,uint8_t* out,size_t cap,
                           size_t* length,Clock::time_point deadline,int family) {
  *length=0;
  size_t width=family==AF_INET?4:family==AF_INET6?16:family==AF_UNSPEC?20:0;
  unsigned count4=0,count6=0;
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
    if(!transfer(fd,header,sizeof header,false,deadline))return false;
    size_t addrlen=ntohl(header[4]);
    int actual=addrlen==sizeof(sockaddr_in)?AF_INET:addrlen==sizeof(sockaddr_in6)?AF_INET6:AF_UNSPEC;
    if(actual==AF_UNSPEC||(family!=AF_UNSPEC&&family!=actual)||
       !transfer(fd,&addr,addrlen,false,deadline)||addr.ss_family!=actual||
       !transfer(fd,&canon,4,false,deadline)||canon)return false;
    const void* p=actual==AF_INET?(const void*)&reinterpret_cast<sockaddr_in*>(&addr)->sin_addr:
                                  (const void*)&reinterpret_cast<sockaddr_in6*>(&addr)->sin6_addr;
    size_t ipbytes=actual==AF_INET?4:16;
    // At most 16 of each family, as the guest's previous separate lookups.
    // Always consume the terminal marker, even for discarded records.
    unsigned& count=actual==AF_INET?count4:count6;
    if(used<=cap&&width<=cap-used&&(family!=AF_UNSPEC||count<16)){
      if(family==AF_UNSPEC){
        memset(out+used,0,20);
        out[used]=actual==AF_INET?4:6;
        memcpy(out+used+4,p,ipbytes);
      }else memcpy(out+used,p,ipbytes);
      used+=width;++count;
    }
  }
  return false;
}
inline bool resolve4(int fd,const char* query,size_t n,uint8_t* out,size_t cap,
                     size_t* length,Clock::time_point deadline) {
  return resolve_family(fd,query,n,out,cap,length,deadline,AF_INET);
}
} // namespace idroid::dns_proxy
