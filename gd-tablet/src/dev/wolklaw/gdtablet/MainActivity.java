package dev.wolklaw.gdtablet;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlarmManager;
import android.app.PendingIntent;
import android.app.admin.DevicePolicyManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.ApplicationInfo;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.http.SslError;
import android.net.wifi.WifiInfo;
import android.net.wifi.WifiManager;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.UserManager;
import android.text.InputType;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.HttpAuthHandler;
import android.webkit.SslErrorHandler;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

/** The GD Tablet kiosk: one full-screen WebView of the venue's GestionDirecte, locked in with lock-task mode. */
public class MainActivity extends Activity {
    // house style, the app variant (BotWatch palette): dark teal-black, mono, 3px corners, magenta and cyan as the only fault
    static final int BG = 0xFF04090B, PANEL = 0xFF0A1517, LINE = 0xFF143A3D, TEXT = 0xFFD4F1EC, MUTED = 0xFF6F9F98,
            ACCENT = 0xFF3DE8C8, ON_ACCENT = 0xFF02130F, CH_A = 0xFFFF2E88, CH_B = 0xFF22D8FF;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Status status = new Status();
    private SecretStore store;
    private Config cfg;
    private String credentialBlob = "";
    private boolean allowHttp;
    private FrameLayout root;
    private WebView web;
    private View bannerView, bar;
    private TextView barText;
    private Button signBtn;
    private Session session;
    private final LoginGuard guard = new LoginGuard();
    private HubWorker worker;
    private Thread workerThread;
    private volatile boolean urlOk;
    private volatile long urlCheckedAt;
    private ViewHook viewHook = ViewHook.NONE;
    private int httpAuthTries;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        allowHttp = (getApplicationInfo().flags & ApplicationInfo.FLAG_TEST_ONLY) != 0;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        store = new SecretStore(this);
        status.appVersion = version();
        root = new FrameLayout(this);
        root.setBackgroundColor(BG);
        setContentView(root);
        applyKioskPolicy();
        loadConfig();
        if (cfg == null) showSetup(null); else startKiosk();
    }

    @Override protected void onResume() {
        super.onResume();
        enterLockTask();
    }

    @Override protected void onDestroy() {
        if (worker != null) worker.stop();
        if (workerThread != null) workerThread.interrupt();
        ui.removeCallbacksAndMessages(null);
        super.onDestroy();
    }

    @Override public boolean dispatchTouchEvent(MotionEvent ev) {
        if (session != null) session.touch();             // every touch restarts the head's idle clock
        return super.dispatchTouchEvent(ev);
    }

    @Override public void onBackPressed() {                 // back moves inside the web app and never leaves the kiosk
        if (web != null && web.canGoBack()) web.goBack();
    }

    // ---- kiosk: device owner, lock-task, home ----

    private void applyKioskPolicy() {
        DevicePolicyManager dpm = (DevicePolicyManager) getSystemService(Context.DEVICE_POLICY_SERVICE);
        status.deviceOwner = dpm.isDeviceOwnerApp(getPackageName());
        if (!status.deviceOwner) return;
        ComponentName admin = new ComponentName(this, AdminReceiver.class);
        try {
            dpm.setLockTaskPackages(admin, new String[]{getPackageName()});
            if (Build.VERSION.SDK_INT >= 28) dpm.setLockTaskFeatures(admin, DevicePolicyManager.LOCK_TASK_FEATURE_NONE);
            dpm.setKeyguardDisabled(admin, true);
            dpm.setStatusBarDisabled(admin, true);
            IntentFilter home = new IntentFilter(Intent.ACTION_MAIN);
            home.addCategory(Intent.CATEGORY_HOME);
            home.addCategory(Intent.CATEGORY_DEFAULT);
            dpm.addPersistentPreferredActivity(admin, home, new ComponentName(this, MainActivity.class));
            dpm.addUserRestriction(admin, UserManager.DISALLOW_SAFE_BOOT);
            dpm.addUserRestriction(admin, UserManager.DISALLOW_ADD_USER);
            dpm.addUserRestriction(admin, UserManager.DISALLOW_MOUNT_PHYSICAL_MEDIA);
            dpm.addUserRestriction(admin, UserManager.DISALLOW_CONFIG_WIFI);   // set Wi-Fi before the kiosk; see README
            dpm.addUserRestriction(admin, UserManager.DISALLOW_INSTALL_APPS);
        } catch (SecurityException e) {
            status.lastError = "kiosk policy refused: " + e.getMessage();
        }
    }

    private void enterLockTask() {
        if (!status.deviceOwner) return;
        ActivityManager am = (ActivityManager) getSystemService(Context.ACTIVITY_SERVICE);
        if (am.getLockTaskModeState() == ActivityManager.LOCK_TASK_MODE_NONE) {
            try { startLockTask(); } catch (RuntimeException e) { status.lastError = "lock task: " + e.getMessage(); }
        }
        status.lockTask = am.getLockTaskModeState() != ActivityManager.LOCK_TASK_MODE_NONE;
    }

    // ---- setup: from an adb push, an intent extra or the form ----

    private void loadConfig() {
        String saved = store.load();
        if (saved != null) {
            try {
                cfg = Config.parse(saved, allowHttp);
                credentialBlob = jsonString(saved, "credential");
                return;
            } catch (Config.ConfigException e) { status.lastError = "saved setup is damaged: " + e.getMessage(); }
        }
        // Only a tablet with no setup takes one from outside; once set up, nothing can replace it but a factory reset.
        String json = getIntent().getStringExtra("config");
        File f = new File(getExternalFilesDir(null), "gd-config.json");
        try {
            if (json == null && f.isFile()) json = new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8);
            if (json != null) {
                Config c = Config.parse(json, allowHttp);
                store.save(c.toJson(jsonString(json, "credential")));
                cfg = c;
                credentialBlob = jsonString(json, "credential");
                if (f.isFile()) f.delete();               // the password does not stay in the clear
            }
        } catch (Config.ConfigException e) {
            status.lastError = "setup refused: " + e.getMessage();
        } catch (Exception e) {
            status.lastError = "setup failed: " + e;
        }
    }

    private static String jsonString(String json, String key) {
        try {
            Object v = Json.parseObject(json).get(key);
            return v instanceof String ? (String) v : "";
        } catch (Json.JsonException e) { return ""; }
    }

    private void showSetup(String error) {
        root.removeAllViews();
        if (error == null) error = status.lastError;
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(32), dp(32), dp(32), dp(32));
        TextView title = glitchTitle(getString(R.string.setup_title));
        col.addView(title);
        col.addView(label(getString(R.string.setup_intro), MUTED, 13));
        col.addView(label(status.deviceOwner ? getString(R.string.kiosk_on) : getString(R.string.kiosk_off),
                status.deviceOwner ? ACCENT : CH_A, 12));
        final EditText url = field(getString(R.string.f_url), false);
        final EditText cred = field(getString(R.string.f_credential), false);
        final EditText gu = field(getString(R.string.f_generic_user), false);
        final EditText gp = field(getString(R.string.f_generic_password), true);
        final EditText idle = field(getString(R.string.f_idle), false);
        idle.setInputType(InputType.TYPE_CLASS_NUMBER);
        final EditText lab = field(getString(R.string.f_label), false);
        for (View v : new View[]{url, cred, gu, gp, idle, lab}) col.addView(v);
        final TextView err = label(error == null ? "" : error, CH_A, 13);
        col.addView(err);
        Button save = button(getString(R.string.setup_save), true);
        col.addView(save);
        save.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                try {
                    Config c = Config.parse(Json.write(new java.util.LinkedHashMap<String, Object>() {{
                        put("url", url.getText().toString());
                        put("credential", cred.getText().toString());
                        put("generic_user", gu.getText().toString());
                        put("generic_password", gp.getText().toString());
                        String m = idle.getText().toString().trim();
                        if (!m.isEmpty()) put("idle_minutes", Long.parseLong(m));
                        put("label", lab.getText().toString());
                    }}), allowHttp);
                    credentialBlob = cred.getText().toString().trim();
                    store.save(c.toJson(credentialBlob));
                    cfg = c;
                    status.lastError = null;
                    startKiosk();
                } catch (Config.ConfigException e) {
                    err.setText(e.getMessage());
                } catch (Exception e) {
                    err.setText(String.valueOf(e));
                }
            }
        });
        ScrollView sv = new ScrollView(this);
        sv.addView(col);
        root.addView(sv, new FrameLayout.LayoutParams(-1, -1));
        enterLockTask();
    }

    // ---- the kiosk screen ----

    private void startKiosk() {
        root.removeAllViews();
        session = new Session(new Session.Clock() {
            @Override public long now() { return android.os.SystemClock.elapsedRealtime(); }
        }, cfg.idleMs(), new Session.Effects() {
            @Override public void onModeChanged(final Session.Mode m, final String reason) {
                ui.post(new Runnable() { @Override public void run() { modeChanged(m, reason); } });
            }
        });
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        bannerView = buildBanner();
        bannerView.setVisibility(View.GONE);
        col.addView(bannerView);
        web = new WebView(this);
        configureWeb(web);
        col.addView(web, new LinearLayout.LayoutParams(-1, 0, 1f));
        bar = buildBar();
        col.addView(bar);
        root.addView(col, new FrameLayout.LayoutParams(-1, -1));

        // a head who was signed in when the app died is not left signed in
        if (getSharedPreferences("gd-state", MODE_PRIVATE).getBoolean("head", false)) {
            wipeSession(false);
            getSharedPreferences("gd-state", MODE_PRIVATE).edit().putBoolean("head", false).apply();
        }
        web.loadUrl(cfg.url);
        tickBar();
        startHub();
    }

    private void configureWeb(WebView w) {
        WebSettings s = w.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(allowHttp ? WebSettings.MIXED_CONTENT_ALWAYS_ALLOW : WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(false);
        s.setBuiltInZoomControls(false);
        w.setBackgroundColor(BG);
        w.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                String u = r.getUrl().toString();
                if (cfg.sameHost(u) || u.equals("about:blank")) return false;
                status.lastError = "blocked a link to another site";
                return true;                                         // the kiosk stays on the venue's host
            }
            @Override public void onPageFinished(WebView v, String url) {
                status.lastLoadSeconds = System.currentTimeMillis() / 1000;
                urlOk = true;
                afterLoad(v);
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (!r.isForMainFrame()) return;
                urlOk = false;
                status.lastError = "page: " + e.getDescription();
                ui.postDelayed(new Runnable() { @Override public void run() { if (web != null) web.reload(); } }, 15_000);
            }
            @Override public void onReceivedSslError(WebView v, SslErrorHandler h, SslError e) {
                h.cancel();                                          // never click through a bad certificate
                urlOk = false;
                status.lastError = "certificate refused";
            }
            @Override public void onReceivedHttpAuthRequest(WebView v, HttpAuthHandler h, String host, String realm) {
                boolean have = !cfg.genericUser.isEmpty();
                if (session.mode() == Session.Mode.GENERIC && have && httpAuthTries++ < LoginGuard.MAX_ATTEMPTS)
                    h.proceed(cfg.genericUser, cfg.genericPassword);
                else h.cancel();
            }
        });
    }

    /** After a page loads: in generic mode, sign the generic account in if the page is a login form. */
    private void afterLoad(final WebView v) {
        if (session.mode() != Session.Mode.GENERIC || cfg.genericUser.isEmpty()) return;
        ui.postDelayed(new Runnable() {
            @Override public void run() {
                v.evaluateJavascript(LoginScript.detect(), new android.webkit.ValueCallback<String>() {
                    @Override public void onReceiveValue(String has) {
                        if (!"true".equals(has)) { guard.signedIn(); httpAuthTries = 0; return; }
                        if (guard.shouldFill(session.mode(), true))
                            v.evaluateJavascript(LoginScript.fill(cfg.genericUser, cfg.genericPassword), null);
                        else if (guard.lastError() != null) status.lastError = guard.lastError();
                    }
                });
            }
        }, 500);
    }

    /** The head signs in or out: wipe the web app's cookies and storage and load the start page again. */
    private void modeChanged(Session.Mode m, String reason) {
        getSharedPreferences("gd-state", MODE_PRIVATE).edit().putBoolean("head", m == Session.Mode.HEAD).apply();
        status.mode = m;
        guard.reset();
        httpAuthTries = 0;
        wipeSession(true);
        tickBar();
    }

    private void wipeSession(final boolean thenLoad) {
        CookieManager cm = CookieManager.getInstance();
        cm.removeAllCookies(new android.webkit.ValueCallback<Boolean>() {
            @Override public void onReceiveValue(Boolean v) {
                CookieManager.getInstance().flush();
                WebStorage.getInstance().deleteAllData();      // localStorage, sessionStorage, IndexedDB, WebSQL
                if (web != null) {
                    web.clearCache(true);
                    web.clearHistory();
                    web.clearFormData();
                    if (thenLoad) web.loadUrl(cfg.url);
                }
            }
        });
    }

    // ---- the bar, the button and the banner ----

    private View buildBar() {
        LinearLayout b = new LinearLayout(this);
        b.setOrientation(LinearLayout.HORIZONTAL);
        b.setGravity(Gravity.CENTER_VERTICAL);
        b.setPadding(dp(16), dp(4), dp(12), dp(4));
        b.setBackgroundColor(PANEL);
        barText = new TextView(this);
        barText.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        barText.setTextSize(12);
        barText.setAllCaps(true);
        b.addView(barText, new LinearLayout.LayoutParams(0, -2, 1f));
        signBtn = button(getString(R.string.sign_in_head), false);
        signBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                if (session.mode() == Session.Mode.GENERIC) session.signInAsHead();
                else session.goGeneric("button");
            }
        });
        b.addView(signBtn, new LinearLayout.LayoutParams(-2, dp(40)));
        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        View line = new View(this);
        line.setBackgroundColor(LINE);
        wrap.addView(line, new LinearLayout.LayoutParams(-1, 1));
        wrap.addView(b);
        return wrap;
    }

    private void tickBar() {
        if (session == null || barText == null) return;
        session.tick();
        boolean head = session.mode() == Session.Mode.HEAD;
        String where = cfg.label.isEmpty() ? "" : " · " + cfg.label;
        if (head) {
            long s = session.remainingMs() / 1000;
            barText.setText(getString(R.string.bar_head, String.format("%d:%02d", s / 60, s % 60)) + where);
            barText.setTextColor(CH_B);
            signBtn.setText(R.string.sign_out);
        } else {
            barText.setText(getString(R.string.bar_generic) + where);
            barText.setTextColor(MUTED);
            signBtn.setText(R.string.sign_in_head);
        }
        ui.removeCallbacks(barTick);
        ui.postDelayed(barTick, 1000);
    }

    private final Runnable barTick = new Runnable() { @Override public void run() { tickBar(); } };

    /** The "being viewed" banner: a magenta/cyan slipped strip across the top. */
    private View buildBanner() {
        FrameLayout f = new FrameLayout(this);
        f.setBackgroundColor(0xFF1A0610);
        String text = getString(R.string.banner_viewed);
        int[] colors = {CH_A, CH_B, Color.WHITE};
        int[] dx = {dp(3), -dp(3), 0};
        for (int i = 0; i < 3; i++) {
            TextView t = new TextView(this);
            t.setText(text);
            t.setTextColor(colors[i]);
            t.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
            t.setTextSize(14);
            t.setAllCaps(true);
            t.setGravity(Gravity.CENTER);
            t.setPadding(dp(12) + dx[i], dp(8), dp(12) - dx[i], dp(8));
            f.addView(t, new FrameLayout.LayoutParams(-1, -2));
        }
        return f;
    }

    /** Called by the hub's "banner" command today, and by the mirror-and-control step when a session starts. */
    public void setViewed(final boolean on) {
        ui.post(new Runnable() {
            @Override public void run() {
                status.banner = on;
                if (bannerView != null) bannerView.setVisibility(on ? View.VISIBLE : View.GONE);
                viewHook.onViewingChanged(on);
            }
        });
    }

    public void setViewHook(ViewHook h) { viewHook = h == null ? ViewHook.NONE : h; }

    // ---- the hub ----

    private void startHub() {
        if (cfg.hub == null) return;
        final Commands commands = new Commands(new Commands.Controller() {
            @Override public void reload() { ui.post(new Runnable() { @Override public void run() { if (web != null) web.reload(); } }); }
            @Override public void goGeneric() {
                ui.post(new Runnable() { @Override public void run() {
                    if (session.mode() == Session.Mode.HEAD) session.goGeneric("hub");
                    else wipeSession(true);
                } });
            }
            @Override public void restartApp() { ui.post(new Runnable() { @Override public void run() { restartNow(); } }); }
            @Override public void setBanner(boolean on) { setViewed(on); }
        });
        HubLink link = new HubLink(cfg.hub, new HttpTransport());
        worker = new HubWorker(link, new HubWorker.ProbeSource() {
            @Override public java.util.Map<String, Object> probe() { return snapshot().toProbe(System.currentTimeMillis() / 1000); }
        }, commands, new HubWorker.ErrorSink() {
            @Override public void hubError(String m) { }
        }, HubProto.POLL_MAX_S);
        workerThread = new Thread(worker, "hub");
        workerThread.setDaemon(true);
        workerThread.start();
    }

    private Status snapshot() {
        long now = System.currentTimeMillis();
        if (now - urlCheckedAt > 30_000) { urlCheckedAt = now; urlOk = HttpTransport.reachable(cfg.url); }
        Status s = status;
        s.urlReachable = urlOk;
        s.mode = session.mode();
        try {
            Intent bat = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (bat != null) {
                int lvl = bat.getIntExtra(BatteryManager.EXTRA_LEVEL, -1), sc = bat.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
                s.batteryPercent = lvl < 0 ? -1 : Math.round(100f * lvl / sc);
                int st = bat.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
                s.charging = st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL;
            }
            ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            Network n = cm.getActiveNetwork();
            NetworkCapabilities nc = n == null ? null : cm.getNetworkCapabilities(n);
            s.wifiConnected = nc != null && nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI);
            s.wifiRssi = Integer.MIN_VALUE;
            if (s.wifiConnected) {
                WifiInfo wi = ((WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE)).getConnectionInfo();
                if (wi != null && wi.getRssi() > -127) s.wifiRssi = wi.getRssi();
            }
        } catch (RuntimeException e) { s.lastError = "status: " + e; }
        if (worker != null && worker.lastHubError() != null) s.lastError = "hub: " + worker.lastHubError();
        return s;
    }

    private void restartNow() {
        Intent i = new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        PendingIntent pi = PendingIntent.getActivity(this, 1, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_CANCEL_CURRENT);
        ((AlarmManager) getSystemService(Context.ALARM_SERVICE)).set(AlarmManager.RTC, System.currentTimeMillis() + 1500, pi);
        ui.postDelayed(new Runnable() { @Override public void run() { System.exit(0); } }, 300);
    }

    // ---- small view helpers ----

    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private TextView label(String t, int color, int sp) {
        TextView v = new TextView(this);
        v.setText(t);
        v.setTextColor(color);
        v.setTextSize(sp);
        v.setTypeface(Typeface.MONOSPACE);
        v.setPadding(0, dp(6), 0, dp(6));
        return v;
    }

    private TextView glitchTitle(String t) {
        FrameLayout f = new FrameLayout(this);
        TextView v = label(t, ACCENT, 26);
        v.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        v.setAllCaps(true);
        v.setShadowLayer(0.01f, dp(3), 0, CH_A);         // channel slip, the one decoration
        return v;
    }

    private EditText field(String hint, boolean password) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setHintTextColor(MUTED);
        e.setTextColor(TEXT);
        e.setTypeface(Typeface.MONOSPACE);
        e.setSingleLine(true);
        e.setInputType(password ? InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD : InputType.TYPE_CLASS_TEXT);
        GradientDrawable g = new GradientDrawable();
        g.setColor(PANEL);
        g.setStroke(1, LINE);
        g.setCornerRadius(dp(3));
        e.setBackground(g);
        e.setPadding(dp(12), dp(10), dp(12), dp(10));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(8);
        e.setLayoutParams(lp);
        return e;
    }

    /** A sharp 3px button; the channel slip sits behind it (cyan left, magenta right). */
    private Button button(String text, boolean primary) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(true);
        b.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        b.setTextSize(12);
        b.setTextColor(primary ? ON_ACCENT : TEXT);
        b.setStateListAnimator(null);
        b.setPadding(dp(16), 0, dp(16), 0);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        GradientDrawable a = rect(CH_B), c = rect(CH_A), face = rect(primary ? ACCENT : PANEL);
        if (!primary) face.setStroke(1, LINE);
        LayerDrawable ld = new LayerDrawable(new GradientDrawable[]{a, c, face});
        ld.setLayerInset(0, 0, 0, dp(3), 0);
        ld.setLayerInset(1, dp(3), 0, 0, 0);
        ld.setLayerInset(2, dp(2), 0, dp(2), 0);
        b.setBackground(ld);
        return b;
    }

    private GradientDrawable rect(int color) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(3));
        return g;
    }

    private String version() {
        try { return getPackageManager().getPackageInfo(getPackageName(), 0).versionName; }
        catch (Exception e) { return "?"; }
    }
}
