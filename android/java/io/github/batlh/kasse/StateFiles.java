package io.github.batlh.kasse;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** Internal snapshots, with no dependency on the Activity or WebView. */
final class StateFiles {
    interface Validator { boolean isValid(String json); }
    private final File main;
    private final File backup;
    private final Validator validator;

    StateFiles(File dir, Validator validator) {
        this.main = new File(dir, "kasse.json");
        this.backup = new File(dir, "kasse.bak.json");
        this.validator = validator;
    }

    private static String read(File f) throws IOException {
        try (FileInputStream in = new FileInputStream(f)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) != -1) out.write(buf, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    /** Empty string is reserved for a fresh installation with no snapshots. */
    synchronized String load() throws IOException {
        boolean damaged = false;
        for (File f : new File[] {main, backup}) {
            if (!f.exists()) continue;
            try {
                String json = read(f);
                if (validator.isValid(json)) return json;
            } catch (IOException ignored) { }
            damaged = true;
        }
        if (damaged) throw new IOException("Kassenstand konnte nicht gelesen werden");
        return "";
    }

    private static void publish(File dest, String json) throws IOException {
        File tmp = File.createTempFile(".kasse-", ".tmp", dest.getParentFile());
        try {
            try (FileOutputStream out = new FileOutputStream(tmp)) {
                out.write(json.getBytes(StandardCharsets.UTF_8));
                out.getFD().sync();
            }
            // Android/Linux same-directory rename replaces the destination.
            // Do not delete an existing valid destination before attempting it.
            if (!tmp.renameTo(dest)) throw new IOException("Kassenstand konnte nicht gespeichert werden");
        } finally {
            tmp.delete();
        }
    }

    /** Explicit recovery must never rotate or overwrite the internal backup. */
    synchronized boolean restore(String json) {
        if (!validator.isValid(json)) return false;
        try {
            // The user may have fixed a snapshot while the error screen was open.
            for (File f : new File[] {main, backup}) {
                if (f.exists() && validator.isValid(read(f))) return false;
            }
            publish(main, json);
            return true;
        } catch (IOException e) {
            return false;
        }
    }

    synchronized boolean save(String json) {
        if (!validator.isValid(json)) return false;
        try {
            if (main.exists()) {
                String old = read(main);
                if (validator.isValid(old)) {
                    // A retry of the same snapshot must preserve an earlier
                    // valid backup. Create/repair redundancy if none is valid.
                    if (old.equals(json) && backup.exists() && validator.isValid(read(backup))) {
                        return true;
                    }
                    publish(backup, old);
                }
            }
            publish(main, json);
            return true;
        } catch (IOException e) {
            return false;
        }
    }
}
