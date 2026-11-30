package dev.wolklaw.gdtablet;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** The tablet's one connection to the hub, and the only class that knows the hub's wire format.
 *  The tablet dials out: it POSTs /v1/poll (its probe and last results), the hub holds the request up to
 *  25 s and answers with commands. Nothing listens on the tablet. If the hub's protocol moves, change only this
 *  class and Transport. */
public final class HubLink {
    public static final class HubException extends Exception {
        public final boolean fatal;       // a refused key will not get better by retrying quickly
        public HubException(String m, boolean fatal) { super(m); this.fatal = fatal; }
    }

    public static final class Response {
        public final int status; public final byte[] body; public final String signature;
        public Response(int status, byte[] body, String signature) { this.status = status; this.body = body; this.signature = signature; }
    }

    /** HTTPS to the hub (HttpTransport on the device, a loopback fake in the tests). */
    public interface Transport {
        Response post(String url, Map<String, String> headers, byte[] body, int timeoutMs) throws IOException;
    }

    private final HubProto.Credential cred;
    private final Transport transport;
    private final SecureRandom rnd = new SecureRandom();

    public HubLink(HubProto.Credential cred, Transport transport) { this.cred = cred; this.transport = transport; }

    /** One poll. Returns the commands the hub sent (each a Map). */
    @SuppressWarnings("unchecked")
    public List<Object> poll(Map<String, Object> probe, List<Map<String, Object>> results, int waitSeconds,
                             long nowSeconds) throws HubException {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("wait", (long) Math.max(0, Math.min(waitSeconds, HubProto.POLL_MAX_S)));
        payload.put("results", results);
        if (probe != null) payload.put("probe", probe);
        byte[] body = Json.write(payload).getBytes(StandardCharsets.UTF_8);
        String path = "/v1/poll";
        byte[] nb = new byte[16];
        rnd.nextBytes(nb);
        String nonce = HubProto.hex(nb);
        Map<String, String> headers;
        try { headers = HubProto.signRequest(cred, "POST", path, body, nowSeconds, nonce); }
        catch (HubProto.ProtoException e) { throw new HubException("bad key", true); }
        headers.put("Content-Type", "application/json");
        Response r;
        try { r = transport.post(cred.url + path, headers, body, (waitSeconds + 15) * 1000); }
        catch (IOException e) { throw new HubException("cannot reach the hub: " + e.getMessage(), false); }
        if (r.status == 401) {
            String err = "";
            try { Object e = Json.parseObject(new String(r.body, StandardCharsets.UTF_8)).get("error"); err = String.valueOf(e); }
            catch (Exception ignored) { }
            if (err.equals("clock")) throw new HubException("the tablet's clock is too far off the hub's", false);
            throw new HubException("the hub refused this key (revoked or wrong credential)", true);
        }
        if (!HubProto.checkResponse(cred.key, r.status, nonce, r.body, r.signature))
            throw new HubException("the hub's answer is not signed with this key", false);
        if (r.status != 200) throw new HubException("the hub answered " + r.status, false);
        try {
            Object c = Json.parseObject(new String(r.body, StandardCharsets.UTF_8)).get("commands");
            return c instanceof List ? (List<Object>) c : new ArrayList<Object>();
        } catch (Json.JsonException e) { throw new HubException("the hub sent something that is not JSON", false); }
    }
}
