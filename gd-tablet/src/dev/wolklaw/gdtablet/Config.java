package dev.wolklaw.gdtablet;

import java.util.LinkedHashMap;
import java.util.Map;

/** What provisioning gives the tablet. Nothing here is built in: the venue's address, the hub credential and the
 *  generic account all arrive at setup. JSON keys: url, credential (sc1...), generic_user, generic_password,
 *  idle_minutes (default 5), label (optional, shown on the bar, for example the department). */
public final class Config {
    public static final int DEFAULT_IDLE_MIN = 5, MIN_IDLE_MIN = 1, MAX_IDLE_MIN = 120;

    public static final class ConfigException extends Exception {
        public ConfigException(String m) { super(m); }
    }

    public final String url;
    public final HubProto.Credential hub;       // null when the tablet is set up without a hub
    public final String genericUser, genericPassword, label;
    public final int idleMinutes;

    private Config(String url, HubProto.Credential hub, String gu, String gp, String label, int idle) {
        this.url = url; this.hub = hub; this.genericUser = gu; this.genericPassword = gp;
        this.label = label; this.idleMinutes = idle;
    }

    public long idleMs() { return idleMinutes * 60_000L; }

    public static Config parse(String json, boolean allowHttp) throws ConfigException {
        Map<String, Object> d;
        try { d = Json.parseObject(json); }
        catch (Json.JsonException e) { throw new ConfigException("the setup is not valid JSON: " + e.getMessage()); }
        String url = str(d, "url");
        if (url.isEmpty()) throw new ConfigException("url is missing");
        if (!(url.startsWith("https://") || (allowHttp && url.startsWith("http://"))))
            throw new ConfigException("url must start with https://");
        if (url.indexOf('/', url.indexOf("://") + 3) < 0 && url.length() <= url.indexOf("://") + 3)
            throw new ConfigException("url has no host");
        HubProto.Credential hub = null;
        String cred = str(d, "credential");
        if (!cred.isEmpty()) {
            try { hub = HubProto.parseCredential(cred, allowHttp); }
            catch (HubProto.ProtoException e) { throw new ConfigException(e.getMessage()); }
        }
        String gu = str(d, "generic_user"), gp = str(d, "generic_password");
        if (gu.isEmpty() != gp.isEmpty()) throw new ConfigException("give both generic_user and generic_password, or neither");
        int idle = DEFAULT_IDLE_MIN;
        Object im = d.get("idle_minutes");
        if (im != null) {
            if (!(im instanceof Number)) throw new ConfigException("idle_minutes must be a number");
            idle = ((Number) im).intValue();
            if (idle < MIN_IDLE_MIN || idle > MAX_IDLE_MIN)
                throw new ConfigException("idle_minutes must be " + MIN_IDLE_MIN + " to " + MAX_IDLE_MIN);
        }
        String label = str(d, "label");
        return new Config(url, hub, gu, gp, label.length() > 40 ? label.substring(0, 40) : label, idle);
    }

    private static String str(Map<String, Object> d, String k) {
        Object v = d.get(k);
        return v instanceof String ? ((String) v).trim() : "";
    }

    /** Back to JSON for the encrypted store (the credential is kept as the original blob). */
    public String toJson(String credentialBlob) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("url", url);
        if (credentialBlob != null && !credentialBlob.isEmpty()) m.put("credential", credentialBlob);
        m.put("generic_user", genericUser);
        m.put("generic_password", genericPassword);
        m.put("idle_minutes", (long) idleMinutes);
        m.put("label", label);
        return Json.write(m);
    }

    /** True when the page's host is the venue's host: the kiosk follows links only inside it. */
    public boolean sameHost(String other) {
        String a = host(url), b = host(other);
        return !a.isEmpty() && a.equalsIgnoreCase(b);
    }

    static String host(String u) {
        int s = u.indexOf("://");
        if (s < 0) return "";
        String rest = u.substring(s + 3);
        int e = rest.length();
        for (char c : new char[]{'/', '?', '#'}) { int k = rest.indexOf(c); if (k >= 0 && k < e) e = k; }
        rest = rest.substring(0, e);
        int at = rest.lastIndexOf('@');
        if (at >= 0) rest = rest.substring(at + 1);
        int colon = rest.lastIndexOf(':');
        if (colon > 0 && rest.indexOf(']') < colon) rest = rest.substring(0, colon);
        return rest;
    }
}
