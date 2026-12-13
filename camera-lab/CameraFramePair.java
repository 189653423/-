// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
import java.util.LinkedHashMap;

/** Handler-confined, bounded, exact timestamp association. Either callback
 * may arrive first. Never return an approximate match or wait for metadata. */
final class CameraFramePair<F,R> {
    interface Match<F,R> { void accept(long timestamp,F frame,R result); }
    private final int limit;
    private final Match<F,R> match;
    private final LinkedHashMap<Long,F> frames=new LinkedHashMap<>();
    private final LinkedHashMap<Long,R> results=new LinkedHashMap<>();
    CameraFramePair(int limit, Match<F,R> match) {
        if(limit<=0) throw new IllegalArgumentException("limit");
        this.limit=limit;
        this.match=match;
    }
    private <T> void put(LinkedHashMap<Long,T> map,long timestamp,T value) {
        map.put(timestamp,value);
        if(map.size()>limit) map.remove(map.keySet().iterator().next());
    }
    void frame(long timestamp,F frame) {
        if(timestamp<=0 || frame==null) return;
        R result=results.remove(timestamp);
        if(result!=null) match.accept(timestamp,frame,result);
        else put(frames,timestamp,frame);
    }
    void result(long timestamp,R result) {
        if(timestamp<=0 || result==null) return;
        F frame=frames.remove(timestamp);
        if(frame!=null) match.accept(timestamp,frame,result);
        else put(results,timestamp,result);
    }
    int pending() {return frames.size()+results.size();}
}
