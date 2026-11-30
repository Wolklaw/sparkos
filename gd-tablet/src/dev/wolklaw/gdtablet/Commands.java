package dev.wolklaw.gdtablet;

import java.util.LinkedHashMap;
import java.util.Map;

/** The commands the hub may send a tablet: this list is the whole of it, and anything else is refused.
 *    {"id":"..","action":"reload"}        reload the page
 *    {"id":"..","action":"generic"}       sign any head out, back to the generic account
 *    {"id":"..","action":"restart_app"}   restart the app
 *    {"id":"..","action":"banner","on":true|false}   switch the "being viewed" banner
 *  Each command carries "expires" (seconds); a stale one is dropped, so a command that sat in a queue
 *  never fires minutes later. */
public final class Commands {
    public static final String[] ACTIONS = {"reload", "generic", "restart_app", "banner"};

    /** The Android side. Each call is only asked for, not waited on. */
    public interface Controller {
        void reload();
        void goGeneric();
        void restartApp();
        void setBanner(boolean on);
    }

    private final Controller c;

    public Commands(Controller c) { this.c = c; }

    /** Runs one command and returns the result to send back: {"id","ok","message"}. */
    public Map<String, Object> handle(Object raw, long nowSeconds) {
        Map<String, Object> r = new LinkedHashMap<>();
        if (!(raw instanceof Map)) return fail(r, null, "a command is an object");
        Map<?, ?> cmd = (Map<?, ?>) raw;
        Object id = cmd.get("id");
        String ids = id instanceof String ? (String) id : null;
        Object exp = cmd.get("expires");
        if (exp instanceof Number && ((Number) exp).longValue() < nowSeconds) return fail(r, ids, "expired");
        Object action = cmd.get("action");
        if ("reload".equals(action)) { c.reload(); return ok(r, ids, "reloading"); }
        if ("generic".equals(action)) { c.goGeneric(); return ok(r, ids, "back to the generic account"); }
        if ("restart_app".equals(action)) { c.restartApp(); return ok(r, ids, "restarting"); }
        if ("banner".equals(action)) {
            Object on = cmd.get("on");
            if (!(on instanceof Boolean)) return fail(r, ids, "banner needs on: true or false");
            c.setBanner((Boolean) on);
            return ok(r, ids, (Boolean) on ? "banner on" : "banner off");
        }
        return fail(r, ids, "unknown action");
    }

    private static Map<String, Object> ok(Map<String, Object> r, String id, String msg) {
        r.put("id", id); r.put("ok", Boolean.TRUE); r.put("message", msg);
        return r;
    }

    private static Map<String, Object> fail(Map<String, Object> r, String id, String msg) {
        r.put("id", id); r.put("ok", Boolean.FALSE); r.put("message", msg);
        return r;
    }
}
