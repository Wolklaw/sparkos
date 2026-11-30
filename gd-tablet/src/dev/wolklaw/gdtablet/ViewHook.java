package dev.wolklaw.gdtablet;

/** The place the next step plugs into: the live screen mirror and remote control.
 *  The kiosk calls {@link #onViewingChanged} whenever the banner turns on or off, and the mirror code (not built
 *  yet) calls {@code MainActivity.setViewed(true)} when a session starts, so the banner is always on while the
 *  screen is watched or controlled. Today the hub switches the banner by hand with the "banner" command. */
public interface ViewHook {
    void onViewingChanged(boolean viewed);

    /** Does nothing. The mirror-and-control step replaces it. */
    ViewHook NONE = new ViewHook() {
        @Override public void onViewingChanged(boolean viewed) { }
    };
}
