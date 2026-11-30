package dev.wolklaw.gdtablet;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** The poll loop: report, take commands, run each once, send the results with the next poll. */
public final class HubWorker implements Runnable {
    public interface ProbeSource { Map<String, Object> probe(); }
    public interface ErrorSink { void hubError(String message); }

    private final HubLink link;
    private final ProbeSource source;
    private final Commands commands;
    private final ErrorSink errors;
    private final int waitSeconds;
    private final List<Map<String, Object>> pending = new ArrayList<>();
    private final List<String> done = new ArrayList<>();
    private volatile boolean stop;
    private long delayMs = 2000;
    private volatile String lastHubError;

    public HubWorker(HubLink link, ProbeSource source, Commands commands, ErrorSink errors, int waitSeconds) {
        this.link = link; this.source = source; this.commands = commands; this.errors = errors; this.waitSeconds = waitSeconds;
    }

    public String lastHubError() { return lastHubError; }

    public void stop() { stop = true; }

    /** One round. Throws HubException when the hub could not be used; the caller waits and tries again. */
    public void step(long nowSeconds) throws HubLink.HubException {
        List<Map<String, Object>> sent = new ArrayList<>(pending);
        List<Object> cmds = link.poll(source.probe(), sent, waitSeconds, nowSeconds);
        pending.removeAll(sent);
        lastHubError = null;
        for (Object c : cmds) {
            String id = c instanceof Map && ((Map<?, ?>) c).get("id") instanceof String ? (String) ((Map<?, ?>) c).get("id") : null;
            if (id != null && done.contains(id)) continue;          // a command runs once, however often it comes
            if (id != null) { done.add(id); while (done.size() > 200) done.remove(0); }
            pending.add(commands.handle(c, nowSeconds));
        }
    }

    @Override public void run() {
        while (!stop) {
            try {
                step(System.currentTimeMillis() / 1000);
                delayMs = 2000;
                if (waitSeconds == 0) sleep(5000);
            } catch (HubLink.HubException e) {
                lastHubError = e.getMessage();
                errors.hubError(e.getMessage());
                sleep(delayMs);
                delayMs = Math.min(delayMs * 2, e.fatal ? 300_000 : 60_000);
            } catch (RuntimeException e) {
                lastHubError = "unexpected: " + e;
                errors.hubError(lastHubError);
                sleep(delayMs);
                delayMs = Math.min(delayMs * 2, 60_000);
            }
        }
    }

    private void sleep(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException e) { stop = true; }
    }
}
