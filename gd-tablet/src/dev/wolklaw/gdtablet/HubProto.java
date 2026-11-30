package dev.wolklaw.gdtablet;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.regex.Pattern;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/** The Spark Connect hub protocol (SCHUB1), the same one the dial-out agent speaks: every request carries
 *  X-SC-Key, X-SC-Time, X-SC-Nonce and X-SC-Sig, an HMAC-SHA256 under the device's own key over
 *  PROTO, METHOD, path-with-query, key id, time, nonce and the SHA-256 of the body. Every response is signed
 *  the same way, bound to the request's nonce. See spark-connect/sparkconnect/hubproto.py. */
public final class HubProto {
    public static final String PROTO = "SCHUB1";
    public static final int POLL_MAX_S = 25;
    public static final String H_KEY = "X-SC-Key", H_TIME = "X-SC-Time", H_NONCE = "X-SC-Nonce", H_SIG = "X-SC-Sig";
    private static final Pattern KEY_ID = Pattern.compile("^[a-z0-9][a-z0-9-]{0,31}$");

    public static final class ProtoException extends Exception {
        public ProtoException(String m) { super(m); }
    }

    /** What enrollment gives a device: the hub address, the key id and the key (64 hex characters). */
    public static final class Credential {
        public final String url, id, key;
        public Credential(String url, String id, String key) { this.url = url; this.id = id; this.key = key; }
    }

    private HubProto() {}

    static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x & 0xff));
        return s.toString();
    }

    static byte[] unhex(String h) throws ProtoException {
        if (h == null || h.length() % 2 != 0) throw new ProtoException("bad key");
        byte[] out = new byte[h.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int v = Character.digit(h.charAt(2 * i), 16) * 16 + Character.digit(h.charAt(2 * i + 1), 16);
            if (Character.digit(h.charAt(2 * i), 16) < 0 || Character.digit(h.charAt(2 * i + 1), 16) < 0)
                throw new ProtoException("bad key");
            out[i] = (byte) v;
        }
        return out;
    }

    public static String bodyHash(byte[] body) {
        try { return hex(MessageDigest.getInstance("SHA-256").digest(body)); }
        catch (Exception e) { throw new IllegalStateException(e); }
    }

    static String mac(String keyHex, String text) throws ProtoException {
        try {
            Mac m = Mac.getInstance("HmacSHA256");
            m.init(new SecretKeySpec(unhex(keyHex), "HmacSHA256"));
            return hex(m.doFinal(text.getBytes(StandardCharsets.UTF_8)));
        } catch (ProtoException e) { throw e; }
        catch (Exception e) { throw new IllegalStateException(e); }
    }

    public static String requestText(String method, String path, String keyId, String ts, String nonce, byte[] body) {
        return String.join("\n", PROTO, method.toUpperCase(), path, keyId, ts, nonce, bodyHash(body));
    }

    public static String responseText(int status, String nonce, byte[] body) {
        return String.join("\n", PROTO + "R", Integer.toString(status), nonce, bodyHash(body));
    }

    public static Map<String, String> signRequest(Credential c, String method, String path, byte[] body,
                                                  long nowSeconds, String nonce) throws ProtoException {
        String ts = Long.toString(nowSeconds);
        Map<String, String> h = new LinkedHashMap<>();
        h.put(H_KEY, c.id);
        h.put(H_TIME, ts);
        h.put(H_NONCE, nonce);
        h.put(H_SIG, mac(c.key, requestText(method, path, c.id, ts, nonce, body)));
        return h;
    }

    public static boolean checkRequest(String keyHex, String method, String path, Map<String, String> h, byte[] body) {
        try {
            String want = mac(keyHex, requestText(method, path, h.get(H_KEY), h.get(H_TIME), h.get(H_NONCE), body));
            return MessageDigest.isEqual(want.getBytes(StandardCharsets.UTF_8),
                    String.valueOf(h.get(H_SIG)).getBytes(StandardCharsets.UTF_8));
        } catch (Exception e) { return false; }
    }

    public static String signResponse(String keyHex, int status, String nonce, byte[] body) throws ProtoException {
        return mac(keyHex, responseText(status, nonce, body));
    }

    public static boolean checkResponse(String keyHex, int status, String nonce, byte[] body, String sig) {
        try {
            return MessageDigest.isEqual(signResponse(keyHex, status, nonce, body).getBytes(StandardCharsets.UTF_8),
                    String.valueOf(sig).getBytes(StandardCharsets.UTF_8));
        } catch (Exception e) { return false; }
    }

    /** 'sc1.' + base64url of {"url","id","key"}, the line the hub prints once at enrollment. */
    public static Credential parseCredential(String blob, boolean allowHttp) throws ProtoException {
        blob = blob == null ? "" : blob.trim();
        if (!blob.startsWith("sc1.")) throw new ProtoException("not a Spark Connect hub credential (it starts with sc1.)");
        Map<String, Object> d;
        try {
            d = Json.parseObject(new String(Base64.getUrlDecoder().decode(blob.substring(4)), StandardCharsets.UTF_8));
        } catch (Exception e) { throw new ProtoException("the credential is damaged"); }
        Object url = d.get("url"), id = d.get("id"), key = d.get("key");
        if (!(url instanceof String) || !(id instanceof String) || !(key instanceof String))
            throw new ProtoException("the credential is damaged");
        String u = (String) url;
        boolean ok = u.startsWith("https://") || (allowHttp && u.startsWith("http://"));
        if (!ok) throw new ProtoException("the hub address must be https://");
        if (!KEY_ID.matcher((String) id).matches() || ((String) key).length() != 64)
            throw new ProtoException("the credential is damaged");
        unhex((String) key);
        return new Credential(u.replaceAll("/+$", ""), (String) id, (String) key);
    }
}
