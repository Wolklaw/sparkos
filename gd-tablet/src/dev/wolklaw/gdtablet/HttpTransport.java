package dev.wolklaw.gdtablet;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Map;

/** HTTPS to the hub with the platform's own HttpURLConnection (system trust store, no extra libraries). */
public final class HttpTransport implements HubLink.Transport {
    @Override public HubLink.Response post(String url, Map<String, String> headers, byte[] body, int timeoutMs) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setRequestMethod("POST");
            c.setConnectTimeout(10_000);
            c.setReadTimeout(timeoutMs);
            c.setDoOutput(true);
            c.setInstanceFollowRedirects(false);
            for (Map.Entry<String, String> h : headers.entrySet()) c.setRequestProperty(h.getKey(), h.getValue());
            try (OutputStream o = c.getOutputStream()) { o.write(body); }
            int status = c.getResponseCode();
            InputStream in = status >= 400 ? c.getErrorStream() : c.getInputStream();
            return new HubLink.Response(status, read(in), c.getHeaderField(HubProto.H_SIG));
        } finally {
            c.disconnect();
        }
    }

    private static byte[] read(InputStream in) throws IOException {
        if (in == null) return new byte[0];
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        int n;
        while ((n = in.read(buf)) > 0 && out.size() < 256 * 1024) out.write(buf, 0, n);
        in.close();
        return out.toByteArray();
    }

    /** True when the venue's page answers at all (any status under 500) within 5 seconds. */
    public static boolean reachable(String url) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            try {
                c.setConnectTimeout(5000);
                c.setReadTimeout(5000);
                c.setInstanceFollowRedirects(false);
                return c.getResponseCode() < 500;
            } finally { c.disconnect(); }
        } catch (IOException e) { return false; }
    }
}
