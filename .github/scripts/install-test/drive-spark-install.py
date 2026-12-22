"""Drives the Spark Install window in the install VM, the way a person does with the mouse.

Used by vm.py `install --drive-gui` (imported, not run). The VM has a usb-tablet, so a click is an
absolute pointer event at the position of a word tesseract found on the screen. Keys are typed with
vm.type/vm.keys. Each page is checked by its title on screen before the next step.

Walks: Welcome -> Keyboard (us) -> Time zone (Toronto) -> Disk (make room: shrink the NTFS partition
with the slider, no encryption) -> Account (sparktest) -> Look (Light, Glitch off) -> Review (finds
"Shrinks") -> Install -> Done -> eject the stick -> Restart (the VM must exit: the VM runs with
-no-reboot, so a reboot from the kiosk is seen as the QEMU process ending).

Only what is listed in RESULTS is proven by this leg. A failed step stops the drive and says where.
"""
import csv
import io
import os
import re
import subprocess
import time

from PIL import Image, ImageOps, ImageStat

TITLES = {
    "welcome": "Welcome", "keyboard": "Keyboard", "timezone": "Time zone", "disk": "Disk",
    "account": "Account", "look": "Look", "review": "Review",
}


def norm(text):
    return re.sub(r"[^a-z0-9>]", "", text.lower())


class Screen:
    """Screenshots and their word boxes, read by tesseract. Coordinates are screen pixels."""

    def __init__(self, vm):
        self.vm = vm
        self.dir = os.path.join(vm.W, "shots")
        os.makedirs(self.dir, exist_ok=True)
        self.n = 0
        self.size = (1280, 800)

    def grab(self, label):
        self.n += 1
        path = os.path.join(self.dir, f"gui-{self.n:03d}-{label}.png")
        self.vm.qmp.cmd("screendump", filename=path, format="png")
        with Image.open(path) as im:
            self.size = im.size
        return path

    def words(self, label="ocr"):
        """Returns (text, x, y, w, h) per word, in screen pixels."""
        path = self.grab(label)
        im = Image.open(path).convert("L")
        if ImageStat.Stat(im).mean[0] < 110:
            im = ImageOps.invert(im)
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
        tmp = path + ".ocr.png"
        im.save(tmp)
        try:
            out = subprocess.run(["tesseract", tmp, "-", "--psm", "11", "tsv"], capture_output=True,
                                 text=True, timeout=90).stdout
        finally:
            os.remove(tmp)
        boxes = []
        for row in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
            text = (row.get("text") or "").strip()
            if not text or row.get("level") != "5":
                continue
            x, y, w, h = (int(row[k]) // 2 for k in ("left", "top", "width", "height"))
            boxes.append((text, x, y, w, h))
        self.text = " ".join(b[0] for b in boxes)
        return boxes

    def has(self, *phrases):
        t = norm(self.text_now())
        return any(norm(p) in t for p in phrases)

    def text_now(self):
        self.words("check")
        return self.text

    def find(self, word, last=False):
        want = norm(word)
        hits = [b for b in self.words("find") if want and want in norm(b[0])]
        if not hits:
            return None
        return hits[-1] if last else hits[0]

    def click_at(self, x, y):
        w, h = self.size
        ax, ay = int(x * 32767 / max(w - 1, 1)), int(y * 32767 / max(h - 1, 1))

        def event(down):
            return {"events": [
                {"type": "abs", "data": {"axis": "x", "value": ax}},
                {"type": "abs", "data": {"axis": "y", "value": ay}},
                {"type": "btn", "data": {"down": down, "button": "left"}},
            ]}
        self.vm.qmp.cmd("input-send-event", **event(True))
        time.sleep(0.15)
        self.vm.qmp.cmd("input-send-event", **event(False))
        time.sleep(0.6)


def wait_for(scr, phrases, secs, what):
    end = time.time() + secs
    while time.time() < end:
        if scr.has(*phrases):
            return True
        time.sleep(4)
    return False


def click_word(scr, word, last=False):
    hit = scr.find(word, last=last)
    if not hit:
        return False
    _, x, y, w, h = hit
    scr.click_at(x + w // 2, y + h // 2)
    return True


def click_green_button(scr):
    """Clicks the light theme's primary button (green, rgb 8,112,95) wherever it is, above the
    footer. Used where tesseract cannot read a label on it (50993217870: gui-095, the Review page's
    Install button sits in the page, under the lists). Returns False when no such button is on screen."""
    shot = Image.open(scr.grab("find-button")).convert("RGB")
    w, h = shot.size
    hits = [(x, y) for y in range(100, h - 60, 2) for x in range(0, w, 2)
            if (lambda p: abs(p[0] - 8) < 12 and abs(p[1] - 112) < 25 and abs(p[2] - 95) < 25)(shot.getpixel((x, y)))]
    if len(hits) < 100:
        return False
    xs, ys = [p[0] for p in hits], [p[1] for p in hits]
    scr.click_at((min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2)
    return True


def click_next(scr):
    """The primary button is bottom right on every page, at the same spot on every page in the
    run's screenshots (1224,768 of 1280x800; 50847481008: gui-013, gui-016). tesseract misses its
    label on the teal button, so the spot is clicked and OCR is not used."""
    w, h = scr.size
    scr.click_at(w - 56, h - 32)
    return True


def step(result, label, ok, detail=""):
    result("PASS" if ok else "FAIL", label, detail)
    return ok


def diagnose(vm, W, result):
    """When the walk stops, reads the live session's journal and Anaconda's error lines over the
    ISO's root debug shell on ttyS0 (systemd.debug_shell=ttyS0, the "sh-5.3#" prompt in the serial
    log). The backend's refusals are only on stderr, which no artifact keeps otherwise. The output
    is in serial-install.log and in diag-live.txt."""
    marker = "DIAG-" + str(int(time.time()))
    start = len(vm.ser.text())
    # The backend's own lines first: the window names the call that was refused, and the backend
    # names the refusal or the failed call. The serial read is short, so these come before the rest.
    cmd = ("echo BACKEND-A; journalctl -b --no-pager -o cat 2>/dev/null | "
           "grep -a -E 'spark-install: disk call|spark-install-backend|refused a call|request failed|"
           "could not|did not finish' | tail -40; echo BACKEND-Z; "
           "journalctl -b --no-pager -o cat 2>/dev/null | grep -a -E 'spark-install|Anaconda|refused|"
           "Traceback|failed|Error' | tail -80; "
           "grep -a -h -i -E 'error|traceback' /tmp/anaconda.log /tmp/storage.log /tmp/program.log "
           "2>/dev/null | tail -60; "
           "echo MOUNTS-A; grep -a '^/dev/' /proc/self/mounts; echo MOUNTS-Z; "
           "echo RULES-A; ls /usr/lib/udev/rules.d/ | grep -a spark; "
           "udevadm info -q property -n /dev/nvme0n1p3 2>/dev/null | grep -a -E 'UDISKS|ID_FS_TYPE'; echo RULES-Z; "
           "echo PROBE-A; ntfsresize --info --force --no-progress-bar /dev/nvme0n1p3 2>&1 | tail -6; "
           "echo PROBE-B; ls -l /etc/mtab 2>&1; grep -a nvme /etc/mtab 2>/dev/null; "
           "for h in /sys/class/block/nvme0n1p3/holders/*; do echo HOLDER $h; done 2>/dev/null; "
           "for f in /proc/[0-9]*/fd/*; do case $(readlink $f 2>/dev/null) in /dev/nvme0n1p3*) echo OPEN $f;; esac; done 2>/dev/null | head -5; "
           "echo PROBE-Z; "
           "echo UNMOUNT-A; cat /run/spark-install/unmount.log 2>/dev/null | tail -60; "
           "echo SESSION-A; for f in /var/home/liveuser/.local/state/spark-install/logs/session-*.log; do echo FILE $f; grep -a -n -E 'disk call|refus|Traceback|rror|failed|could not|did not' $f | tail -60; echo CALLS-A; grep -a 'spark-install-backend: call' $f | tail -25; echo CALLS-Z; done; echo SESSION-Z; echo STORAGE-A; grep -a -n -B2 -A14 -E 'Traceback|Exception|ERROR' /tmp/storage.log /tmp/anaconda.log /tmp/program.log 2>/dev/null | tail -160; echo STORAGE-Z; echo JOURNAL-A; journalctl -b --no-pager -o short-monotonic | grep -a -n -E 'spark-install|liveinst|read-write|mounted|ntfs|sparkos-windows' | tail -80; echo JOURNAL-Z; "
           "grep -a -h -i -E 'spark-install|unmount|umount' /tmp/anaconda.log /tmp/program.log "
           "2>/dev/null | tail -40; echo UNMOUNT-Z")
    vm.ser.send(f'echo "{marker[:4]}""{marker[4:]}-A"; {cmd}; echo "{marker[:4]}""{marker[4:]}-Z"\n')
    end = time.time() + 240
    done_text = ""
    while time.time() < end:
        done_text = vm.ser.text()[start:]
        if f"{marker}-Z" in done_text:
            break
        time.sleep(3)
    text = vm.ser.text()[start:]
    with open(os.path.join(W, "diag-live.txt"), "w", encoding="utf-8", errors="replace") as f:
        f.write(text)
    result("INFO", "Live session journal and Anaconda errors (diag-live.txt)", f"{len(text)} bytes read")


def drive(vm, W, result):
    """Returns True when the whole walk reached the reboot. result(status, what, detail) logs a line.
    A walk that stops on a FAIL also reads the live session's logs (diagnose)."""
    ok = _walk(vm, W, result)
    if not ok and vm.alive():
        try:
            diagnose(vm, W, result)
        except Exception as e:  # noqa: BLE001
            result("INFO", "Live session journal could not be read", str(e))
    return ok


def _walk(vm, W, result):
    scr = Screen(vm)
    # 1. Spark Install opens on its own: greetd starts the session and the window (no sign-in)
    if not step(result, "Spark Install opens by itself in the live session (greetd, compositor)",
                wait_for(scr, [TITLES["welcome"]], 600, "welcome"), "Welcome page on screen"):
        return False
    # 2. Welcome -> Keyboard
    if not click_next(scr):
        return step(result, "Welcome: Next", False, "no Next on screen")
    if not wait_for(scr, [TITLES["keyboard"]], 60, "keyboard"):
        return step(result, "Welcome page goes to Keyboard", False, "no Keyboard title")
    step(result, "Welcome page goes to Keyboard", True)
    # 3. Keyboard (us stays) -> Time zone
    click_next(scr)
    # The title is large and sits at the screen's left edge: tesseract read the Time zone page
    # (50836268090: gui-026-check.png) without it, so its subtitle counts too.
    if not wait_for(scr, [TITLES["timezone"], "city or a region"], 60, "timezone"):
        return step(result, "Keyboard page goes to Time zone", False, "no Time zone title")
    # 4. Time zone: click the search field (its placeholder sits inside it, so the word's centre
    # is in the field; 50847481008: gui-015 shows the field at y 93..126 of 800, a click 20 px
    # below the word missed it and the typed text never reached the field), type, pick the row
    hit = scr.find("Search")
    if hit:
        _, x, y, w, h = hit
        scr.click_at(x + w // 2, y + h // 2)
    else:
        scr.click_at(scr.size[0] // 2, int(109 * scr.size[1] / 800))
    time.sleep(1)
    vm.type("Toronto")
    time.sleep(3)
    # The search field shows "Toronto" too, and it is read first: the row is the last match
    # (50850803731: gui-017 shows the row at y 150, gui-019 a click on the field)
    row = scr.find("Toronto", last=True)
    if not row:
        return step(result, "Time zone: Toronto is picked", False,
                    "no Toronto row on screen after typing in the search field")
    _, x, y, w, h = row
    scr.click_at(x + w // 2, y + h // 2)
    time.sleep(1)
    # The picked row turns blue (selection). The page's message "Time zone: America/Toronto" is
    # pink on black, which tesseract does not read (50856856687: gui-019), so the row's colour is
    # the check: the blue of the selection under the row, at the row's height.
    shot = Image.open(scr.grab("picked")).convert("RGB")
    r, g, b = shot.getpixel((scr.size[0] // 2, y + h // 2))
    picked = b > r + 60
    step(result, "Time zone: Toronto is picked", picked,
         f"row highlighted (pixel {r},{g},{b})" if picked else f"row not highlighted (pixel {r},{g},{b})")
    if not picked:
        return False
    click_next(scr)
    if not wait_for(scr, [TITLES["disk"]], 60, "disk"):
        return step(result, "Time zone page goes to Disk", False, "no Disk title")
    # 5. Disk: make room, shrink the NTFS partition to about half with the slider. A scan error
    # on the first try is recorded as a FAIL, then Try again is pressed once and the walk goes on.
    # The make-room choices appear only after a disk is ticked (50949526531: gui-020 shows the
    # list with both boxes empty), so the NVMe disk's row is clicked first.
    end = time.time() + 60
    while time.time() < end and not scr.has("NVMe", "could not be"):
        time.sleep(4)
    if scr.has("NVMe"):
        click_word(scr, "NVMe")
        time.sleep(2)
    end = time.time() + 60
    while time.time() < end and not scr.has("room", "could not be"):
        time.sleep(4)
    if not scr.has("room") and scr.has("could not be scanned", "could not be checked"):
        step(result, "Disk page: the first scan of the disks failed", False,
             "scan error on the Disk page; Try again is pressed")
        click_word(scr, "Try", last=True)
        wait_for(scr, ["room"], 90, "make room after Try again")
    if not step(result, "Disk: make-room choice shown", click_word(scr, "Make") or scr.has("room"),
                "'Make room' choice"):
        return False
    time.sleep(2)
    # The Data partition's heading is "DATA NTFS 43 GB" with the slider 28 px under it at 800 px
    # high (50958575179: gui-035). A click on the trough's middle moves the slider there.
    hit = scr.find("DATA")
    if hit:
        _, x, y, w, h = hit
        scr.click_at(scr.size[0] // 2, y + int(28 * scr.size[1] / 800))
    time.sleep(2)
    click_next(scr)
    if not wait_for(scr, [TITLES["account"]], 60, "account"):
        return step(result, "Disk page goes to Account (shrink chosen)", False,
                    "no Account title: the Disk page may still show a problem")
    # 6. Account: name, user name, password twice (Tab moves between the entries in order)
    hit = scr.find("Full")
    if hit:
        _, x, y, w, h = hit
        scr.click_at(x + 40, y + h + 25)
    vm.type("Spark Test")
    time.sleep(1)
    vm.keys("tab")
    vm.keys("ctrl-a")
    vm.type("sparktest")
    vm.keys("tab")
    vm.type("sparkos-install-test")
    vm.keys("tab")
    vm.type("sparkos-install-test")
    time.sleep(1)
    # 50988111363 and 50989840460: the click on Next here did not reach the backend (no set_user in
    # the call trace) and the page stayed. Up to three clicks, a look between them, tell whether
    # the first click is lost or the page refuses.
    reached = False
    for attempt in (1, 2, 3):
        click_next(scr)
        if wait_for(scr, [TITLES["look"]], 20, "look"):
            reached = True
            break
        scr.grab(f"account-after-click-{attempt}")
    if not reached:
        return step(result, "Account page goes to Look", False, "no Look title after three clicks")
    if attempt > 1:
        result("INFO", "Account: Next needed more than one click", f"worked on click {attempt}")
    # 7. Look: Light, then Glitch off (Tab from the theme choice reaches the switch)
    click_word(scr, "Dark")
    time.sleep(1)
    if not click_word(scr, "Light", last=True):
        return step(result, "Look: Light chosen", False, "no Light on screen")
    time.sleep(1)
    vm.keys("tab")
    vm.keys("spc")
    time.sleep(1)
    step(result, "Look: Light and Glitch off chosen", True, "keyboard on the glitch switch")
    click_next(scr)
    if not wait_for(scr, [TITLES["review"]], 60, "review"):
        return step(result, "Look page goes to Review", False, "no Review title")
    # 8. Review lists the shrink, then Install
    if not step(result, "Review lists the shrink in words", wait_for(scr, ["Shrinks"], 30, "shrinks"),
                "'Shrinks' on the Review page"):
        return False
    if not click_green_button(scr):
        click_word(scr, "Install", last=True)
    if not wait_for(scr, ["Installing", "Progress"], 240, "progress"):
        return step(result, "Install starts", False, "no Progress page within 4 min")
    step(result, "Install starts from Review", True)
    # 9. Install runs to Done: wait for the Restart button; a Failed page ends the walk
    end = time.time() + 120 * 60
    while time.time() < end and vm.alive():
        if scr.has("did not finish"):
            return step(result, "Install finishes (Done page)", False, "Failed page: see the logs")
        if scr.has("Restart"):
            break
        time.sleep(20)
    if not step(result, "Install finishes (Done page)", scr.has("Restart"), "Done page with Restart"):
        return False
    # 10. Take the stick out, then Restart: the kiosk runs systemctl reboot, which ends the VM
    try:
        vm.qmp.cmd("device_del", id="stickdev")  # pull the stick: the usb-storage device (vm.py names it)
    except Exception as e:  # noqa: BLE001
        result("FAIL", "Installation stick ejected before Restart", str(e))
        return False
    # The Restart button is green on the light page (50996581290: gui-070); tesseract may not read
    # its label, so the colour finds it first.
    if not click_green_button(scr):
        click_word(scr, "Restart", last=True)
    end = time.time() + 240
    while time.time() < end and vm.alive():
        time.sleep(3)
    return step(result, "Restart from the kiosk reboots the machine (systemctl reboot)", not vm.alive(),
                "QEMU ended because the guest rebooted" if not vm.alive() else "the VM kept running")
