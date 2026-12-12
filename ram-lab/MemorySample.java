// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.IOException;
/** PSS counts a shared page proportionally; never substitute RSS when denied. */
final class MemorySample {
    static long read(File file) {
        try (BufferedReader in = new BufferedReader(new FileReader(file))) {
            return parse(in);
        } catch (IOException | SecurityException e) { return -1; }
    }
    static long parse(BufferedReader in) throws IOException {
        for (String line; (line = in.readLine()) != null;) {
            if (!line.startsWith("Pss:")) continue;
            String[] fields = line.substring(4).trim().split("\\s+");
            if (fields.length != 2 || !fields[1].equals("kB")) return -1;
            try {
                long n = Long.parseLong(fields[0]);
                return n >= 0 ? n : -1;
            } catch (NumberFormatException e) { return -1; }
        }
        return -1;
    }
}
