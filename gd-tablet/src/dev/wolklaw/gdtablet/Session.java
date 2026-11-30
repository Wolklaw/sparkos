package dev.wolklaw.gdtablet;

/** Who the tablet is signed in as, and when a department head is signed back out.
 *  The tablet starts in GENERIC. A head taps "Sign in as me" (HEAD); every touch restarts the idle clock; when
 *  the clock runs out, or the hub says go generic, the session is wiped and the generic account is signed in again.
 *  No Android here: the clock and the wipe are passed in, so a plain JVM test can run it. */
public final class Session {
    public enum Mode { GENERIC, HEAD }

    public interface Clock { long now(); }

    /** The Android side: wipe the WebView's cookies and storage, then reload the start page. */
    public interface Effects {
        void onModeChanged(Mode mode, String reason);
    }

    private final Clock clock;
    private final Effects fx;
    private volatile long idleMs;
    private volatile Mode mode = Mode.GENERIC;
    private volatile long lastTouch;

    public Session(Clock clock, long idleMs, Effects fx) {
        this.clock = clock; this.idleMs = idleMs; this.fx = fx;
    }

    public Mode mode() { return mode; }

    public void setIdleMs(long ms) { idleMs = ms; }

    /** A head tapped "Sign in as me": wipe the generic session so the venue's own login page shows. */
    public void signInAsHead() {
        if (mode == Mode.HEAD) { touch(); return; }
        mode = Mode.HEAD;
        lastTouch = clock.now();
        fx.onModeChanged(Mode.HEAD, "head");
    }

    /** Any touch on the screen. Only matters while a head is signed in. */
    public void touch() { if (mode == Mode.HEAD) lastTouch = clock.now(); }

    /** Call about once a second. Returns true when it signed the head out. */
    public boolean tick() {
        if (mode == Mode.HEAD && clock.now() - lastTouch >= idleMs) {
            goGeneric("idle");
            return true;
        }
        return false;
    }

    /** Back to the generic account now: idle timeout, the "Sign out" button, the hub, or a restart. */
    public void goGeneric(String reason) {
        mode = Mode.GENERIC;
        fx.onModeChanged(Mode.GENERIC, reason);
    }

    /** Milliseconds left before the head is signed out; -1 when no head is signed in. */
    public long remainingMs() {
        return mode == Mode.HEAD ? Math.max(0, idleMs - (clock.now() - lastTouch)) : -1;
    }
}
