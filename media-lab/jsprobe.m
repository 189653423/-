#import <Foundation/Foundation.h>
#import <JavaScriptCore/JavaScriptCore.h>
int main(void){@autoreleasepool{
 JSContext *c=[JSContext new]; if(!c)return 1;
 JSValue *v=[c evaluateScript:@"(()=>{const a=Array.from({length:10000},(_,i)=>i);const m=new Map(a.map(x=>[x,x*x]));const b=new Uint8Array([0,127,255]);return JSON.parse(JSON.stringify(a.reduce((x,y)=>x+y,0)))===49995000&&m.get(9999)===99980001&&b[2]===255&&2n**63n>0n})()"];
 if(c.exception||![v toBool]){NSLog(@"JS failed %@",c.exception);return 1;}
 puts("done");return 0;
}}
