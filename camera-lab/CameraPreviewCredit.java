// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

/** Per-client, camera-handler confined preview transport window. Stills do not
 * consume credit. A receipt means the guest read the entire preceding preview. */
final class CameraPreviewCredit {
    private final boolean enabled;
    private boolean outstanding;
    CameraPreviewCredit(boolean enabled) { this.enabled=enabled; }
    boolean enabled() { return enabled; }
    boolean ready() { return !enabled || !outstanding; }
    void sent() {
        if (!enabled) return;
        if (outstanding) throw new IllegalStateException("preview already outstanding");
        outstanding=true;
    }
    void received() { if (enabled) outstanding=false; }
}
