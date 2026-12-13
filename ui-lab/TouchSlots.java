// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

import java.util.Arrays;

/** Input slots are owned until released. Callers serialize dispatch and resets. */
final class TouchSlots {
    static final int FREE = -1, SYNTHETIC = -2;
    private final int[] owners;
    private final long[] lifetimes;
    private long serial;
    TouchSlots(int capacity) {
        owners = new int[capacity];
        lifetimes = new long[capacity];
        Arrays.fill(owners, FREE);
    }
    int find(int owner, boolean assign) {
        if (owner == FREE || owner < SYNTHETIC) return -1;
        for (int i = 0; i < owners.length; i++)
            if (owners[i] == owner) return i;
        if (assign)
            for (int i = 0; i < owners.length; i++)
                if (owners[i] == FREE) {
                    owners[i] = owner;
                    lifetimes[i] = ++serial;
                    return i;
                }
        return -1;
    }
    boolean isFree(int slot) { return owners[slot] == FREE; }
    boolean isOwner(int slot, int owner) { return owners[slot] == owner; }
    long lifetime(int slot) { return lifetimes[slot]; }
    boolean holds(int slot, int owner, long lifetime) {
        return owners[slot] == owner && lifetimes[slot] == lifetime;
    }
    void release(int slot) { owners[slot] = FREE; }
    void reset() { Arrays.fill(owners, FREE); }
}
