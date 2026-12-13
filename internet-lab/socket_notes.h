// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
#include <sys/epoll.h>
namespace idroid::socket_notes {
inline constexpr uint32_t read_closed=0x2,write_closed=0x4,connected=0x800,disconnected=0x1000;
inline uint32_t interest(bool established,uint32_t wanted,uint32_t reported){
 if(reported&disconnected)return 0;
 if(!established)return EPOLLOUT;
 uint32_t pending=wanted&~reported,events=0;
 if(pending&read_closed)events|=EPOLLRDHUP;
 if(pending&(read_closed|write_closed|disconnected))events|=EPOLLERR|EPOLLHUP;
 return events;
}
// A peer FIN is read-side shutdown, not a fully disconnected socket.
// Do not consume SO_ERROR or invent a reset/timeout notification.
inline uint32_t transition(bool& established,uint32_t events){
 if(!established){
  if(events&(EPOLLERR|EPOLLHUP))return disconnected;
  if(!(events&EPOLLOUT))return 0;
  established=true;
  return connected|((events&EPOLLRDHUP)?read_closed:0);
 }
 if(events&EPOLLHUP)return disconnected|read_closed|write_closed;
 return (events&EPOLLRDHUP)?read_closed:0;
}
}
