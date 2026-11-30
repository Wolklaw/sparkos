package dev.wolklaw.gdtablet;

/** Decides when the generic account is typed into the venue's login page, and stops after a few failures so a
 *  wrong password is never hammered into the web app. The page script only reports whether it found a login form. */
public final class LoginGuard {
    public static final int MAX_ATTEMPTS = 3;
    private int attempts;
    private String lastError;

    /** A login form was found on a page and the tablet is in generic mode: should the script fill it in? */
    public boolean shouldFill(Session.Mode mode, boolean haveCredentials) {
        if (mode != Session.Mode.GENERIC || !haveCredentials) return false;
        if (attempts >= MAX_ATTEMPTS) {
            lastError = "generic sign-in failed " + MAX_ATTEMPTS + " times: check the account";
            return false;
        }
        attempts++;
        return true;
    }

    /** A page loaded with no login form: the sign-in worked (or was never needed). */
    public void signedIn() { attempts = 0; lastError = null; }

    /** The mode changed or the page was wiped: start counting again. */
    public void reset() { attempts = 0; lastError = null; }

    public String lastError() { return lastError; }
}
