#pragma once
#include <cstdint>
namespace idroid::ipc {
uint32_t fileport_bind(int task,int32_t pid,uint64_t token,uint64_t* key);
uint64_t fileport_resolve(int task,int32_t pid,uint32_t name,uint64_t* key);
bool fileport_live(uint64_t key,uint64_t token);
void fileport_cancel(int task,int32_t pid,uint32_t name,uint64_t key);
}
