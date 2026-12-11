package io.github.batlh.kasse;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.charset.StandardCharsets;

/** Host-side actual snapshot I/O using synthetic valid payloads. This is not WebView QA. */
public class StateFilesTest {
    private static int tests;
    private static void check(boolean ok, String detail) {
        if (!ok) throw new AssertionError(detail);
        tests++;
    }
    private static String data(String name) {
        return "{\"v\":1,\"eventName\":\"" + name + "\",\"articles\":[],\"log\":[],\"startCash\":{},\"nextId\":1}";
    }
    public static void main(String[] args) throws Exception {
        File dir = Files.createTempDirectory(new File(args[0]).toPath(), "state-qa-").toFile();
        String first=data("Käßé"), second=data("zweiter Stand"), third=data("dritter Stand");
        StateFiles s = new StateFiles(dir, x -> first.equals(x) || second.equals(x) || third.equals(x));
        File main = new File(dir, "kasse.json"), bak = new File(dir, "kasse.bak.json");
        check(s.load().isEmpty(), "Fresh state");
        check(s.save(first) && first.equals(s.load()), "UTF-8 round trip");
        check(s.save(second) && second.equals(s.load()), "Replace state");
        check(first.equals(new String(Files.readAllBytes(bak.toPath()), StandardCharsets.UTF_8)), "Previous valid snapshot");
        check(s.save(second) && s.save(second), "Identical snapshots can be retried");
        check(first.equals(Files.readString(bak.toPath())), "Duplicate saves preserve prior distinct recovery snapshot");
        Files.write(main.toPath(), "{truncated".getBytes(StandardCharsets.UTF_8));
        check(first.equals(s.load()), "Corrupt primary recovers backup");
        check(!s.save("{}") && first.equals(s.load()), "Invalid save rejected");
        check(s.save(third) && third.equals(s.load()), "Save after recovery");
        check(first.equals(new String(Files.readAllBytes(bak.toPath()), StandardCharsets.UTF_8)), "Corrupt main never replaces good backup");
        Files.write(main.toPath(), "broken".getBytes(StandardCharsets.UTF_8));
        Files.write(bak.toPath(), "broken".getBytes(StandardCharsets.UTF_8));
        try { s.load(); throw new AssertionError("Double corruption must not look like first run"); }
        catch (IOException expected) { tests++; }
        check("broken".equals(new String(Files.readAllBytes(main.toPath()), StandardCharsets.UTF_8)), "Corrupt bytes preserved");
        check(!s.restore("{}"), "Invalid export rejected");
        check("broken".equals(Files.readString(main.toPath())), "Invalid restore leaves primary");
        Files.writeString(bak.toPath(), first);
        check(!s.restore(second), "Newly readable backup blocks restore");
        check(first.equals(Files.readString(bak.toPath())), "Valid backup preserved");
        Files.writeString(bak.toPath(), "broken");
        check(s.restore(second) && second.equals(s.load()), "Explicit restore");
        check("broken".equals(Files.readString(bak.toPath())), "Restore never rotates backup");
        check(!s.restore(first) && second.equals(s.load()), "Newly readable primary blocks restore");
        check(s.save(second) && second.equals(Files.readString(bak.toPath())), "Retry repairs damaged backup");
        Files.delete(bak.toPath());
        check(s.save(second) && second.equals(Files.readString(bak.toPath())), "Retry creates missing redundancy");
        System.out.println(tests + " StateFiles assertions passed; synthetic data only.");
    }
}
