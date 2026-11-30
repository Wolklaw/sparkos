package dev.wolklaw.gdtablet;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Plain-Java tests, no framework: run test/run.sh. Each check prints FAIL with its name; the exit code says if any failed. */
public final class TestMain {
    static int passed, failed;

    static void check(String name, boolean ok) {
        if (ok) passed++; else { failed++; System.out.println("FAIL " + name); }
    }

    static void eq(String name, Object want, Object got) {
        boolean ok = want == null ? got == null : want.equals(got);
        if (!ok) System.out.println("   want " + want + " got " + got);
        check(name, ok);
    }

    // a vector computed by the hub's own hubproto.py (key = ab x32, key id tab-1)
    static final String KEY = "abababababababababababababababababababababababababababababababab";
    static final String BLOB = "sc1.eyJ1cmwiOiJodHRwczovL2h1Yi5leGFtcGxlLnRlc3QiLCJpZCI6InRhYi0xIiwia2V5IjoiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYmFiYWJhYiJ9";

    static final class Clock implements Session.Clock { long t; public long now() { return t; } }

    static final class Fx implements Session.Effects {
        final List<String> log = new ArrayList<>();
        public void onModeChanged(Session.Mode m, String reason) { log.add(m + ":" + reason); }
    }

    static final class Ctl implements Commands.Controller {
        final List<String> log = new ArrayList<>();
        public void reload() { log.add("reload"); }
        public void goGeneric() { log.add("generic"); }
        public void restartApp() { log.add("restart"); }
        public void setBanner(boolean on) { log.add("banner=" + on); }
    }

    public static void main(String[] a) throws Exception {
        sessionTests();
        loginGuardTests();
        configTests();
        commandTests();
        statusTests();
        protoTests();
        hubTests();
        jsonTests();
        System.out.println(passed + " passed, " + failed + " failed");
        System.exit(failed == 0 ? 0 : 1);
    }

    // ---- idle sign-out timer ----
    static void sessionTests() {
        Clock c = new Clock(); Fx fx = new Fx();
        Session s = new Session(c, 5 * 60_000L, fx);
        eq("starts generic", Session.Mode.GENERIC, s.mode());
        check("tick in generic does nothing", !s.tick() && fx.log.isEmpty());
        eq("remaining is -1 in generic", -1L, s.remainingMs());
        s.signInAsHead();
        eq("head after sign-in", Session.Mode.HEAD, s.mode());
        eq("sign-in wipes once", Arrays.asList("HEAD:head"), fx.log);
        c.t = 4 * 60_000L; check("not out at 4 min", !s.tick());
        eq("remaining at 4 min", 60_000L, s.remainingMs());
        c.t = 4 * 60_000L + 59_000; s.touch();                      // a touch restarts the clock
        c.t = 9 * 60_000L; check("touch restarted the clock", !s.tick());
        c.t = 4 * 60_000L + 59_000 + 5 * 60_000L - 1; check("one ms before the limit", !s.tick());
        c.t += 1; check("signed out exactly at the limit", s.tick());
        eq("back to generic", Session.Mode.GENERIC, s.mode());
        eq("idle log", Arrays.asList("HEAD:head", "GENERIC:idle"), fx.log);
        check("a second tick does nothing", !s.tick());
        s.touch(); eq("touch in generic is ignored", 2, fx.log.size());
        s.signInAsHead(); s.signInAsHead(); eq("second sign-in does not wipe again", 3, fx.log.size());
        s.goGeneric("button"); eq("button goes generic", Session.Mode.GENERIC, s.mode());
        s.setIdleMs(1000); s.signInAsHead(); c.t += 1000; check("idle time can change", s.tick());
    }

    static void loginGuardTests() {
        LoginGuard g = new LoginGuard();
        check("fills in generic", g.shouldFill(Session.Mode.GENERIC, true));
        check("never fills for a head", !g.shouldFill(Session.Mode.HEAD, true));
        check("never fills without credentials", !g.shouldFill(Session.Mode.GENERIC, false));
        check("second try", g.shouldFill(Session.Mode.GENERIC, true));
        check("third try", g.shouldFill(Session.Mode.GENERIC, true));
        check("stops after three", !g.shouldFill(Session.Mode.GENERIC, true));
        check("says why", g.lastError() != null && g.lastError().contains("3"));
        g.signedIn(); check("success resets", g.shouldFill(Session.Mode.GENERIC, true) && g.lastError() == null);
        g.reset(); check("reset clears", g.shouldFill(Session.Mode.GENERIC, true));
    }

    // ---- config parsing ----
    static void configTests() throws Exception {
        Config c = Config.parse("{\"url\":\"https://gd.example.test/app\"}", false);
        eq("default idle", 5, c.idleMinutes);
        eq("idle ms", 300_000L, c.idleMs());
        check("no hub", c.hub == null);
        Config f = Config.parse("{\"url\":\"https://gd.example.test\",\"credential\":\"" + BLOB + "\",\"generic_user\":\"dept\","
                + "\"generic_password\":\"pw\",\"idle_minutes\":10,\"label\":\"Hall A\"}", false);
        eq("idle set", 10, f.idleMinutes);
        eq("hub id", "tab-1", f.hub.id);
        eq("hub url", "https://hub.example.test", f.hub.url);
        eq("label", "Hall A", f.label);
        Config again = Config.parse(f.toJson(BLOB), false);
        eq("round trip url", f.url, again.url);
        eq("round trip password", "pw", again.genericPassword);
        eq("round trip hub key", KEY, again.hub.key);
        bad("missing url", "{}", false);
        bad("http refused", "{\"url\":\"http://gd.example.test\"}", false);
        bad("not json", "nope", false);
        bad("half an account", "{\"url\":\"https://x.test\",\"generic_user\":\"u\"}", false);
        bad("idle too low", "{\"url\":\"https://x.test\",\"idle_minutes\":0}", false);
        bad("idle too high", "{\"url\":\"https://x.test\",\"idle_minutes\":999}", false);
        bad("idle not a number", "{\"url\":\"https://x.test\",\"idle_minutes\":\"5\"}", false);
        bad("bad credential", "{\"url\":\"https://x.test\",\"credential\":\"sc1.zzz\"}", false);
        bad("wrong credential kind", "{\"url\":\"https://x.test\",\"credential\":\"abc\"}", false);
        check("http allowed in dev", Config.parse("{\"url\":\"http://10.0.2.2:8080/\"}", true) != null);
        check("long label cut", Config.parse("{\"url\":\"https://x.test\",\"label\":\"" + new String(new char[80]).replace('\0', 'x') + "\"}", false).label.length() == 40);
        check("same host", c.sameHost("https://GD.example.test/other"));
        check("other host blocked", !c.sameHost("https://evil.test/"));
        check("userinfo trick blocked", !c.sameHost("https://gd.example.test@evil.test/"));
        check("no scheme is not same host", !c.sameHost("javascript:alert(1)"));
    }

    static void bad(String name, String json, boolean http) {
        try { Config.parse(json, http); check(name, false); } catch (Config.ConfigException e) { check(name, true); }
    }

    // ---- command handling ----
    static void commandTests() {
        Ctl ctl = new Ctl(); Commands cm = new Commands(ctl);
        eq("reload ok", true, cm.handle(map("id", "1", "action", "reload"), 100).get("ok"));
        cm.handle(map("id", "2", "action", "generic"), 100);
        cm.handle(map("id", "3", "action", "restart_app"), 100);
        cm.handle(map("id", "4", "action", "banner", "on", Boolean.TRUE), 100);
        cm.handle(map("id", "5", "action", "banner", "on", Boolean.FALSE), 100);
        eq("each action reached the controller", Arrays.asList("reload", "generic", "restart", "banner=true", "banner=false"), ctl.log);
        ctl.log.clear();
        Map<String, Object> r = cm.handle(map("id", "6", "action", "wipe_device"), 100);
        eq("unknown refused", false, r.get("ok")); eq("unknown id echoed", "6", r.get("id"));
        eq("banner needs a boolean", false, cm.handle(map("id", "7", "action", "banner", "on", "yes"), 100).get("ok"));
        eq("expired dropped", "expired", cm.handle(map("id", "8", "action", "reload", "expires", 50L), 100).get("message"));
        eq("fresh command runs", true, cm.handle(map("id", "9", "action", "reload", "expires", 200L), 100).get("ok"));
        eq("not an object", false, cm.handle("reload", 100).get("ok"));
        eq("nothing ran for refused commands", Arrays.asList("reload"), ctl.log);
    }

    static Map<String, Object> map(Object... kv) {
        Map<String, Object> m = new LinkedHashMap<>();
        for (int i = 0; i < kv.length; i += 2) m.put((String) kv[i], kv[i + 1]);
        return m;
    }

    // ---- the status payload ----
    @SuppressWarnings("unchecked")
    static void statusTests() throws Exception {
        Status s = new Status();
        s.appVersion = "0.1.0"; s.urlReachable = true; s.batteryPercent = 80; s.charging = true;
        s.wifiConnected = true; s.wifiRssi = -61; s.mode = Session.Mode.HEAD; s.banner = true;
        s.deviceOwner = true; s.lockTask = true; s.lastError = "page: timeout"; s.lastLoadSeconds = 1700000000L;
        Map<String, Object> p = s.toProbe(1700000100L);
        eq("probe version", 1L, p.get("probe"));
        eq("kind", "tablet", p.get("kind"));
        eq("app version", "0.1.0", p.get("app_version"));
        eq("reachable", true, p.get("url_reachable"));
        eq("battery", 80L, ((Map<String, Object>) p.get("battery")).get("percent"));
        eq("charging", true, ((Map<String, Object>) p.get("battery")).get("charging"));
        eq("wifi rssi", -61L, ((Map<String, Object>) p.get("wifi")).get("rssi_dbm"));
        eq("mode head", "head", p.get("mode"));
        eq("banner", true, p.get("banner"));
        eq("last error", "page: timeout", p.get("last_error"));
        Status u = new Status();
        Map<String, Object> q = u.toProbe(5);
        eq("mode generic", "generic", q.get("mode"));
        check("unknown battery is null", ((Map<String, Object>) q.get("battery")).get("percent") == null);
        check("unknown rssi is null", ((Map<String, Object>) q.get("wifi")).get("rssi_dbm") == null);
        check("no error is null", q.get("last_error") == null);
        Map<String, Object> back = Json.parseObject(Json.write(p));
        eq("payload survives JSON", "head", back.get("mode"));
        check("payload carries no secret", !Json.write(p).contains("password") && !Json.write(p).contains(KEY));
    }

    // ---- the wire format, against a vector made by the hub's Python ----
    static void protoTests() throws Exception {
        HubProto.Credential c = HubProto.parseCredential(BLOB, false);
        eq("credential id", "tab-1", c.id);
        Map<String, String> h = HubProto.signRequest(c, "POST", "/v1/poll", "{\"wait\":0}".getBytes(StandardCharsets.UTF_8), 1700000000L, "n0n1");
        eq("request signature matches hubproto.py", "bebebac0c958d1dc9fa8642245926428895bc688caa4c8968dde357baf3f7462", h.get("X-SC-Sig"));
        eq("response signature matches hubproto.py", "1b971a919943d579cc7eb0d5e77be63ab2677aabe830c87659cb165aba2a334c",
                HubProto.signResponse(KEY, 200, "n0n1", "{\"commands\":[]}".getBytes(StandardCharsets.UTF_8)));
        check("checkRequest accepts it", HubProto.checkRequest(KEY, "POST", "/v1/poll", h, "{\"wait\":0}".getBytes(StandardCharsets.UTF_8)));
        check("checkRequest rejects a changed body", !HubProto.checkRequest(KEY, "POST", "/v1/poll", h, "{\"wait\":1}".getBytes(StandardCharsets.UTF_8)));
        try { HubProto.parseCredential(BLOB, false).hashCode(); } catch (Exception e) { check("parse twice", false); }
        try {
            HubProto.parseCredential("sc1." + java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(
                    "{\"url\":\"http://h.test\",\"id\":\"a\",\"key\":\"".concat(KEY).concat("\"}").getBytes(StandardCharsets.UTF_8)), false);
            check("http hub refused", false);
        } catch (HubProto.ProtoException e) { check("http hub refused", true); }
    }

    // ---- the poll loop against a fake hub on loopback ----
    static final class FakeHub {
        final HttpServer srv;
        final List<Map<String, Object>> received = new ArrayList<>();
        final List<Object> toSend = new ArrayList<>();
        volatile int forceStatus = 0;
        volatile boolean badSig;
        FakeHub() throws IOException {
            srv = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            srv.createContext("/v1/poll", new com.sun.net.httpserver.HttpHandler() {
                public void handle(HttpExchange ex) throws IOException {
                    byte[] body = readAll(ex.getRequestBody());
                    Map<String, String> h = new LinkedHashMap<>();
                    for (String k : new String[]{"X-SC-Key", "X-SC-Time", "X-SC-Nonce", "X-SC-Sig"}) h.put(k, ex.getRequestHeaders().getFirst(k));
                    int status = 200; byte[] out;
                    if (forceStatus != 0) { status = forceStatus; out = "{\"error\":\"auth\"}".getBytes(StandardCharsets.UTF_8); }
                    else if (!HubProto.checkRequest(KEY, "POST", "/v1/poll", h, body)) { status = 401; out = "{\"error\":\"auth\"}".getBytes(StandardCharsets.UTF_8); }
                    else {
                        try { synchronized (received) { received.add(Json.parseObject(new String(body, StandardCharsets.UTF_8))); } }
                        catch (Exception e) { }
                        Map<String, Object> resp = new LinkedHashMap<>(); resp.put("commands", new ArrayList<>(toSend)); toSend.clear();
                        out = Json.write(resp).getBytes(StandardCharsets.UTF_8);
                    }
                    String sig;
                    try { sig = HubProto.signResponse(KEY, status, h.get("X-SC-Nonce"), out); } catch (Exception e) { throw new IOException(e); }
                    if (badSig) sig = "00";
                    ex.getResponseHeaders().add("X-SC-Sig", sig);
                    ex.sendResponseHeaders(status, out.length);
                    ex.getResponseBody().write(out); ex.close();
                }
            });
            srv.start();
        }
        String blob() {
            String raw = "{\"url\":\"http://127.0.0.1:" + srv.getAddress().getPort() + "\",\"id\":\"tab-1\",\"key\":\"" + KEY + "\"}";
            return "sc1." + java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(raw.getBytes(StandardCharsets.UTF_8));
        }
    }

    static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream(); byte[] b = new byte[4096]; int n;
        while ((n = in.read(b)) > 0) o.write(b, 0, n);
        return o.toByteArray();
    }

    @SuppressWarnings("unchecked")
    static void hubTests() throws Exception {
        FakeHub hub = new FakeHub();
        try {
            HubProto.Credential cred = HubProto.parseCredential(hub.blob(), true);
            Ctl ctl = new Ctl(); Commands cm = new Commands(ctl);
            Status st = new Status(); st.appVersion = "0.1.0";
            HubWorker w = new HubWorker(new HubLink(cred, new HttpTransport()), () -> st.toProbe(System.currentTimeMillis() / 1000), cm, m -> { }, 0);
            long now = System.currentTimeMillis() / 1000;
            w.step(now);
            check("hub got a probe", hub.received.size() == 1 && hub.received.get(0).get("probe") != null);
            eq("probe says tablet", "tablet", ((Map<String, Object>) hub.received.get(0).get("probe")).get("kind"));
            hub.toSend.add(map("id", "c1", "action", "reload"));
            hub.toSend.add(map("id", "c2", "action", "banner", "on", Boolean.TRUE));
            hub.toSend.add(map("id", "c3", "action", "format_disk"));
            w.step(now);
            eq("commands ran", Arrays.asList("reload", "banner=true"), ctl.log);
            w.step(now);
            List<Object> results = (List<Object>) hub.received.get(2).get("results");
            eq("three results came back on the next poll", 3, results.size());
            eq("refused one reported", false, ((Map<String, Object>) results.get(2)).get("ok"));
            hub.toSend.add(map("id", "c1", "action", "reload"));       // the same id again
            w.step(now);
            eq("a repeated id does not run twice", 2, ctl.log.size());
            hub.toSend.add(map("id", "c4", "action", "restart_app", "expires", now - 10));
            w.step(now); eq("a stale command is dropped", 2, ctl.log.size());

            hub.forceStatus = 401;
            try { w.step(now); check("401 is fatal", false); }
            catch (HubLink.HubException e) { check("401 is fatal", e.fatal); }
            hub.forceStatus = 0;
            hub.badSig = true;
            try { w.step(now); check("unsigned answer refused", false); }
            catch (HubLink.HubException e) { check("unsigned answer refused", e.getMessage().contains("signed")); }
            hub.badSig = false;
            // a wrong key never gets in
            HubProto.Credential wrong = new HubProto.Credential(cred.url, "tab-1", "cd" + KEY.substring(2));
            try { new HubLink(wrong, new HttpTransport()).poll(null, new ArrayList<Map<String, Object>>(), 0, now); check("wrong key refused", false); }
            catch (HubLink.HubException e) { check("wrong key refused", e.fatal); }
        } finally { hub.srv.stop(0); }
        // hub down: an ordinary, retryable error
        FakeHub dead = new FakeHub(); String deadBlob = dead.blob(); dead.srv.stop(0);
        HubProto.Credential gone = HubProto.parseCredential(deadBlob, true);
        try { new HubLink(gone, new HttpTransport()).poll(null, new ArrayList<Map<String, Object>>(), 0, 1L); check("hub down", false); }
        catch (HubLink.HubException e) { check("hub down is retryable", !e.fatal); }
    }

    static void jsonTests() throws Exception {
        Map<String, Object> m = Json.parseObject("{\"a\":[1,2.5,true,null,\"x\\n\\u00e9\"],\"b\":{\"c\":\"d\"}}");
        eq("nested", "d", ((Map<?, ?>) m.get("b")).get("c"));
        eq("list size", 5, ((List<?>) m.get("a")).size());
        String out = Json.write(map("s", "</script><!-- \"q\"\\"));
        check("script-safe output", !out.contains("</") && !out.contains(" "));
        eq("string survives", "</script><!-- \"q\"\\", Json.parseObject(out).get("s"));
        try { Json.parse("{\"a\":"); check("truncated JSON refused", false); } catch (Json.JsonException e) { check("truncated JSON refused", true); }
        try { Json.parse("{} extra"); check("trailing text refused", false); } catch (Json.JsonException e) { check("trailing text refused", true); }
    }
}
