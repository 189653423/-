// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
import java.util.Objects;
/** Used under NetworkLink.class monitor. Android guarantees onAvailable
 * before properties for a new default network (API 26+). */
final class DefaultNetworkState<N>{
    private N active;
    boolean available(N network){
        if(Objects.equals(active,network))return false;
        active=network;return true;
    }
    boolean matches(N network){return active!=null&&Objects.equals(active,network);}
    boolean lost(N network){
        if(!matches(network))return false;
        active=null;return true;
    }
}
