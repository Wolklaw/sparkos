package dev.wolklaw.gdtablet;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Starts the kiosk after a reboot. The persistent home setting does the same; this is the second way in. */
public final class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context ctx, Intent intent) {
        if (Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) {
            try { ctx.startActivity(new Intent(ctx, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }
            catch (RuntimeException ignored) { }
        }
    }
}
