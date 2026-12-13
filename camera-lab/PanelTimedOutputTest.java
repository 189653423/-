// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
import java.nio.ByteBuffer;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
public final class PanelTimedOutputTest {
    static void check(boolean ok) { if(!ok)throw new AssertionError(); }
    static byte[] msg(int value) {return ByteBuffer.allocate(4).putInt(value).array();}
    public static void main(String[] args) throws Exception {
        PanelOutput<Object> q=new PanelOutput<>();
        Object a=new Object(),b=new Object();
        q.reset(a);
        AtomicReference<Throwable> fail=new AtomicReference<>();
        SynchronousQueue<Integer> consumed=new SynchronousQueue<>();
        Thread reader=new Thread(()->{
            try {
                for(int i=0;i<20000;i++){
                    PanelOutput.Batch<Object> batch=q.take();
                    check(batch.owner==a && batch.bytes.length==8);
                    ByteBuffer p=ByteBuffer.wrap(batch.bytes);
                    check(p.getInt()==i && p.getInt()==~i);
                    check(consumed.offer(i,5,TimeUnit.SECONDS));
                }
            }catch(Throwable t){fail.set(t);}
        });
        reader.setDaemon(true);
        reader.start();
        for(int i=0;i<20000;i++){
            q.offerTimed(a,msg(i),msg(~i));
            Integer done=consumed.poll(5,TimeUnit.SECONDS);
            check(done!=null && done==i);
        }
        reader.join(5000);
        check(!reader.isAlive() && fail.get()==null && q.size()==0);
        q.offerTimed(a,msg(1),msg(2));
        check(q.size()==2);
        q.reset(b);
        q.offerTimed(a,msg(3),msg(4));
        q.offerTimed(b,null,msg(5));
        check(q.size()==1 && ByteBuffer.wrap(q.take().bytes).getInt()==5);
        System.out.println("PASS: 20000 timestamp/event pairs delivered atomically in one batch; reconnect and accounting preserved");
    }
}
