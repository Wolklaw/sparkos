package dev.wolklaw.gdtablet;

import java.util.LinkedHashMap;
import java.util.Map;

/** The report the tablet sends the hub with every poll. It uses the hub's probe envelope ("probe": 1) with
 *  "kind": "tablet" so the screens can tell it from a Linux machine's probe. */
public final class Status {
    public String appVersion = "";
    public boolean urlReachable;
    public int batteryPercent = -1;       // -1 = unknown
    public boolean charging;
    public boolean wifiConnected;
    public int wifiRssi = Integer.MIN_VALUE;   // dBm, MIN_VALUE = unknown
    public Session.Mode mode = Session.Mode.GENERIC;
    public boolean banner;
    public boolean deviceOwner;
    public boolean lockTask;
    public String lastError;              // null = none
    public long lastLoadSeconds;          // when the page last finished loading, 0 = never

    public Map<String, Object> toProbe(long nowSeconds) {
        Map<String, Object> p = new LinkedHashMap<>();
        p.put("probe", 1L);
        p.put("kind", "tablet");
        p.put("time", nowSeconds);
        p.put("app_version", appVersion);
        p.put("url_reachable", urlReachable);
        Map<String, Object> bat = new LinkedHashMap<>();
        bat.put("percent", batteryPercent < 0 ? null : (Object) (long) batteryPercent);
        bat.put("charging", charging);
        p.put("battery", bat);
        Map<String, Object> wifi = new LinkedHashMap<>();
        wifi.put("connected", wifiConnected);
        wifi.put("rssi_dbm", wifiRssi == Integer.MIN_VALUE ? null : (Object) (long) wifiRssi);
        p.put("wifi", wifi);
        p.put("mode", mode == Session.Mode.HEAD ? "head" : "generic");
        p.put("banner", banner);
        p.put("device_owner", deviceOwner);
        p.put("lock_task", lockTask);
        p.put("last_error", lastError);
        p.put("last_load", lastLoadSeconds == 0 ? null : (Object) lastLoadSeconds);
        return p;
    }
}
