"""Disk: the disks SparkOS may use, their partitions drawn to scale, the one choice made with them
(the whole disk, free space, or making room by shrinking or deleting), and optional encryption.

Every change goes to Anaconda at once (select_disks, new_plan, shrink, remove, set_encryption,
apply). The validation report from apply decides whether Next goes on, and the sentences on this
page name the disk, its model and its size. The plan is kept only while storage.plan_valid says
the disks still match the ones it was made for; a change to the disks drops it.
"""

import hashlib
import sys

from gi.repository import Gtk

import lang as _lang
try:
    from .. import a11y
except ImportError:
    import a11y
from .. import storage as S
from .. import mounts
from .. import strings
from ..app import Page

FAILED_NOTICES = ("disk_scan_failed", "disk_check_failed")   # Next stays off while one shows
HEADROOM = 256 * 1024 * 1024     # on top of Anaconda's minimum size, so a shrink leaves room
MIN_PASSPHRASE = 8               # the backend refuses a shorter one (server.py PASSPHRASE)
SCENARIO_KEYS = {"whole": "disk_scenario_whole", "free": "disk_scenario_free",
                 "make-room": "disk_scenario_room"}
BITLOCKER_KEYS = ("welcome_bitlocker_title", "welcome_bitlocker_lead", "welcome_bitlocker_a",
                  "welcome_bitlocker_b", "welcome_bitlocker_c")


def _rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _size(n):
    return _lang.local_units(S._size(n), strings.current())


def _rows(disks) -> list:
    """(disk, size, [(partition, size)]) for the session log when the disks look changed."""
    return [(d.name, d.size, [(p.name, p.size) for p in d.partitions]) for d in disks]


class DiskPage(Page):
    title_key = "disk_title"

    def __init__(self):
        super().__init__()
        self._app = None
        self._pal = a11y.palette(a11y.load())
        self._gen = 0             # bumps on every load: replies from an older load are dropped
        self._disks = []          # the offered disks (storage.Disk) from the last load
        self._fingerprint = None  # of the disks the choices were made for
        self._free = {}           # disk name -> free bytes
        self._required = None     # bytes the install needs
        self._notice = ""         # a sentence that stays until the user changes a choice
        self._notice_text = ""    # the backend's sentence for a notice that names a partition
        self._applied = None      # the key of the choices Anaconda has accepted
        self._pending = None      # the key being sent to Anaconda now
        self._errors = []         # the validation errors for the applied key
        self._quiet = False       # True while the page sets widgets itself
        self._areas = []
        self._checking = False    # a re-check of the disks is in flight
        self._verified = False    # the re-check passed; the next leave may go on
        self._after_send = None   # called once the choice is sent (accepted or refused)
        self._inputs = None       # (usable, devices, formats, shrink, refused) of the last load

        self.intro = Gtk.Label(xalign=0, wrap=True)
        self.intro.add_css_class("body")
        strings.show(self.intro.set_text, "disk_intro")

        self.disk_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.disk_checks = {}
        self.shrink_scales = {}
        self.shrink_values = {}
        self.delete_checks = {}
        self.part_reason = {}
        self.disk_parts = {}

        self.scenario_checks = {}
        self.scenario_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        first = None
        for key in S.SCENARIOS:
            check = Gtk.CheckButton()
            strings.show(check.set_label, SCENARIO_KEYS[key])
            if first is None:
                first = check
            else:
                check.set_group(first)
            check.connect("toggled", self._changed)
            strings.show(lambda text, box=check: a11y.name(box, text), SCENARIO_KEYS[key])
            self.scenario_checks[key] = check
            self.scenario_box.append(check)

        self.reclaim = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        self.encrypt = Gtk.CheckButton()
        strings.show(self.encrypt.set_label, "disk_encrypt")
        self.encrypt.connect("toggled", self._changed)
        self.encrypt_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.pass_one = self._entry("disk_pass")
        self.pass_two = self._entry("disk_pass_again")
        self.encrypt_warn = Gtk.Label(xalign=0, wrap=True)
        self.encrypt_warn.add_css_class("warn")
        strings.show(self.encrypt_warn.set_text, "disk_pass_warn")
        for widget in (self._title("disk_pass"), self.pass_one, self._title("disk_pass_again"),
                       self.pass_two, self.encrypt_warn):
            self.encrypt_box.append(widget)
        self.pass_one.connect("changed", self._changed)
        self.pass_two.connect("changed", self._changed)
        self.encrypt_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.encrypt_section.append(self.encrypt)
        self.encrypt_section.append(self.encrypt_box)

        self.bitlocker_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.bitlocker_box.add_css_class("panel")
        self.bitlocker_box.set_visible(False)
        self.bitlocker_text = Gtk.Label(xalign=0, wrap=True)
        self.bitlocker_text.add_css_class("warn")
        strings.follow(self.bitlocker_text.set_text,
                       lambda: "\n".join(strings.t(k) for k in BITLOCKER_KEYS), slot=("disk", "bitlocker"))
        self.bitlocker_box.append(self.bitlocker_text)

        self.summary = Gtk.Label(xalign=0, wrap=True)
        self.summary.add_css_class("body")
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.message.set_visible(False)
        self.try_again_button = Gtk.Button()
        strings.show(self.try_again_button.set_label, "disk_try_again")
        strings.show(lambda text: a11y.name(self.try_again_button, text), "disk_try_again")
        self.try_again_button.set_visible(False)
        self.try_again_button.connect("clicked", lambda _button: self.try_again())

        for widget in (self.intro, self._title("disk_list"), self.disk_list, self.bitlocker_box,
                       self.scenario_box, self.reclaim, self.encrypt_section, self.summary,
                       self.message, self.try_again_button):
            self.append(widget)
        # the sentences of the choice are drawn again on a language switch (_relanguage)
        strings.follow(lambda _none: self._relanguage(), lambda: None, slot=("disk", "language"))

    def _title(self, key) -> Gtk.Label:
        label = Gtk.Label(xalign=0)
        label.add_css_class("micro")
        strings.show(label.set_text, key)
        return label

    def _entry(self, key) -> Gtk.Entry:
        entry = Gtk.Entry()
        entry.set_visibility(False)
        strings.show(lambda text: a11y.name(entry, text), key)
        return entry

    # --- the page -----------------------------------------------------------------------------

    def enter(self, app) -> None:
        self._app = app
        app.install_guard = lambda proceed: self.verify_for_install(app, proceed)
        self._load()

    def leave(self, app) -> bool:
        """Next asks Anaconda again before the page goes on: the disks must be the ones the choice
        was made for. Back needs no check. The page stays when the disks changed."""
        if app.direction < 0 or self._verified:
            self._verified = False
            return True
        if self._checking:
            return False

        def checked(verdict):
            if app.current is not self:
                return
            if verdict == "same" and not self._errors:
                self._verified = True
                app.next()
            elif verdict == "changed":
                self._load()
        self._verify(checked)
        return False

    def say_notice(self, key) -> None:
        """Shows a sentence (a key from strings) on this page until the user changes a choice."""
        self._notice = key
        self._show_message()

    def verify_for_install(self, app, proceed) -> None:
        """Right before the install starts: proceed(True) when the disks still match the choice,
        else the Disk page is shown again with the change and proceed(False)."""
        def checked(verdict):
            if verdict != "same" or self._errors:
                if verdict == "changed":
                    app.go(app.pages.index(self))
                proceed(False)
                return
            proceed(True)
        self._verify(checked)

    def try_again(self) -> None:
        """Reads the disks again after a failed scan or check. A new load drops the choices, as any
        load does; the page says what happened until the scan answers."""
        self._load()

    def can_next(self) -> bool:
        if self._notice in FAILED_NOTICES:
            return False
        plan, passphrase = self._current()
        if plan is None or not S.plan_valid(plan, self._disks) or not self._passphrase_ok():
            return False
        key = self._key(plan, passphrase)
        if key != self._applied or self._pending is not None:
            return False
        if self._blocking(plan):
            return False
        return not self._errors

    @property
    def plan(self):
        """The choice the user made, while the disks still match it; None otherwise."""
        plan, _passphrase = self._current()
        if plan is None or not S.plan_valid(plan, self._disks):
            return None
        return plan

    # --- loading the disks ----------------------------------------------------------------------

    def _load(self) -> None:
        self._gen += 1
        gen = self._gen
        if self._notice in FAILED_NOTICES:
            self._notice = ""       # a new load says what it finds; a failure sentence is replaced
            self._notice_text = ""
        self._pending = None
        self._applied = None
        self._errors = []
        self._checking = False
        self._after_send = None
        self._collect(gen, lambda *facts: self._finish_load(gen, *facts), self._fail_load(gen))

    def _fail_load(self, gen):
        def fail(message):
            if gen == self._gen:
                self._disks = []
                self._fingerprint = None
                self._inputs = None
                self._build(clear=True)
                self._notice = "disk_scan_failed"
                # An unmount failure names the partition: the backend's bilingual sentence is shown as is.
                self._notice_text = message if message.startswith(mounts.UNMOUNT_PREFIX) else ""
                self._refresh()
        return fail

    def _collect(self, gen, done, fail) -> None:
        """Asks Anaconda for the disks as they are now, then calls
        done(usable, devices, formats, required, offered, shrink, free, refused), or fail(message).
        refused: the partitions whose shrink question Anaconda refused twice."""
        self._run(gen, [("scan", ())],
                  lambda _r: self._run(gen, [("usable_disks", ()), ("devices", ())],
                                       lambda r: self._got_devices(gen, r[0], r[1], done, fail), fail),
                  fail)

    def _got_devices(self, gen, usable, devices, done, fail) -> None:
        # Only the usable disks and their partitions: Anaconda also lists the live system's own
        # devices (e.g. "/LiveOS/squashfs.img"), which the backend rightly refuses as device names.
        names = [d for d in usable if d in devices]
        names += [c for d in names for c in devices[d].get("children", []) if c in devices]
        if not names:
            done(usable, devices, {}, 0, [], {}, {}, set())
            return
        self._run(gen, [("format_data", (names,)), ("required_size", ())],
                  lambda r: self._got_formats(gen, usable, devices, r[0], r[1], done, fail), fail)

    def _got_formats(self, gen, usable, devices, formats, required, done, fail) -> None:
        offered = S.disks_from(devices, usable, formats=formats, lang=strings.current())
        if not offered:
            done(usable, devices, formats, required, offered, {}, {}, set())
            return
        names = [d.name for d in offered]
        self._run(gen, [("select_disks", (names,)), ("new_plan", (S.MODE_KEEP,))],
                  lambda r: self._probe(gen, r[1], usable, devices, formats, required, offered,
                                        done, fail),
                  fail)

    def _probe(self, gen, path, usable, devices, formats, required, offered, done, fail) -> None:
        """Asks Anaconda which partitions can shrink and how much free space each disk has, then
        takes the selection back: only the disk the user picks is ever selected. Runs after the
        scan has finished. A shrink question refused twice is not a failure of the page: that
        partition just can't be shrunk right now."""
        parts = [p.name for d in offered for p in d.partitions if not p.protected]

        def got_shrink(answers):
            shrink = {n: ok and bool(value) for n, (ok, value) in zip(parts, answers)}
            refused = {n for n, (ok, _value) in zip(parts, answers) if not ok}
            can = [n for n in parts if shrink[n]]
            # Anaconda's GetFormatData has no minimum size: the smallest size a shrinkable
            # partition can have comes from GetDeviceSizeLimits. A partition whose limits can't
            # be had gets no minimum, so it is not offered for shrinking.
            self._ask_each(gen, [("size_limits", (path, n)) for n in can],
                           lambda lim: got_limits(shrink, refused, can, lim))

        def got_limits(shrink, refused, can, limits):
            with_min = {n: dict(f) for n, f in formats.items()}
            for n, (ok, value) in zip(can, limits):
                if ok and value and int(value[0]) > 0:
                    with_min.setdefault(n, {})["min-size"] = int(value[0])
                else:
                    shrink[n] = False
                    if not ok:
                        refused.add(n)

            def got_free(results):
                free = {d.name: int(results[i]) for i, d in enumerate(offered)}
                self._run(gen, [("select_disks", ([],)), ("new_plan", (S.MODE_KEEP,))],
                          lambda _r: done(usable, devices, with_min, required, offered, shrink, free,
                                          refused),
                          fail)
            self._run(gen, [("free_space", ([d.name],)) for d in offered], got_free, fail)
        self._ask_each(gen, [("is_shrinkable", (path, n)) for n in parts], got_shrink)

    def _ask_each(self, gen, calls, done) -> None:
        """Asks each (name, args) call in turn, then asks again the ones that were refused: one retry.
        done(answers) gets (ok, value) for every call, in order. Replies from an older load are
        dropped."""
        answers = [None] * len(calls)

        def ask(indexes, after):
            pending = list(indexes)

            def step():
                if gen != self._gen:
                    return
                if not pending:
                    after()
                    return
                i = pending.pop(0)
                name, args = calls[i]

                def answered(ok, result):
                    if gen != self._gen:
                        return
                    answers[i] = (ok, result)
                    step()
                self._app.client.call(name, *args, done=answered)
            step()

        def retry():
            ask([i for i, a in enumerate(answers) if not a[0]], lambda: done(answers))
        ask(range(len(calls)), retry)

    def _min_sizes(self, formats) -> dict:
        return {n: int(f["min-size"]) + HEADROOM for n, f in formats.items() if "min-size" in f}

    def _finish_load(self, gen, usable, devices, formats, required, offered, shrink, free,
                     refused) -> None:
        if gen != self._gen:
            return
        self._disks = S.disks_from(devices, usable, formats=formats, shrinkable=shrink,
                                   min_sizes=self._min_sizes(formats), lang=strings.current(),
                                   probe_refused=refused)
        self._inputs = (usable, devices, formats, shrink, refused)
        self._free = free
        self._required = int(required) if required is not None else None
        fingerprint = S.fingerprint(self._disks)
        changed = self._fingerprint is not None and fingerprint != self._fingerprint
        self._fingerprint = fingerprint
        self._build(clear=True)
        if changed:
            self._notice = "disk_changed"
        self._refresh()

    def _verify(self, done) -> None:
        """Scans the disks again and compares them with the ones the choice was made for. done("same"
        | "changed" | "failed"). On "same" with a valid choice the choice is sent again, because a
        rescan can reset what Anaconda had applied; done runs once it is accepted or refused."""
        gen = self._gen
        self._checking = True

        def finish(verdict):
            self._checking = False
            done(verdict)

        def got(usable, devices, formats, required, offered, shrink, free, refused):
            disks = S.disks_from(devices, usable, formats=formats, shrinkable=shrink,
                                 min_sizes=self._min_sizes(formats), lang=strings.current(),
                                 probe_refused=refused)
            plan, passphrase = self._current()
            changed = (self._fingerprint is None or S.fingerprint(disks) != self._fingerprint
                       or (plan is not None and not S.plan_valid(plan, disks)))
            if changed:
                self._notice = "disk_changed"
                print("spark-install: disk call: the disks changed since the choice. before="
                      f"{_rows(self._disks)} after={_rows(disks)} plan_valid="
                      f"{plan is None or S.plan_valid(plan, disks)}", file=sys.stderr, flush=True)
                finish("changed")
                return
            if plan is None or not S.plan_valid(plan, self._disks) or not self._passphrase_ok():
                finish("same")
                return
            self._applied = None
            self._pending = None
            self._errors = []
            self._after_send = lambda: finish("same")
            self._send(plan, passphrase, self._key(plan, passphrase))

        def failed(_message):
            # The disks could not be read again: the choice stays, Next stays off, Try again rescans.
            if gen == self._gen:
                self._notice = "disk_check_failed"
                self._notice_text = ""
                self._refresh()
            finish("failed")
        self._collect(gen, got, failed)

    # --- building the widgets -------------------------------------------------------------------

    def _build(self, clear) -> None:
        """Draws one row per offered disk, with its partitions. Each load starts with no choices."""
        self._quiet = True
        try:
            while (child := self.disk_list.get_first_child()) is not None:
                self.disk_list.remove(child)
            while (child := self.reclaim.get_first_child()) is not None:
                self.reclaim.remove(child)
            self.disk_checks, self.shrink_scales, self.shrink_values = {}, {}, {}
            self.delete_checks, self.part_reason, self.disk_parts = {}, {}, {}
            self._areas = []
            for disk in self._disks:
                self._add_disk(disk)
            if clear:
                self._clear_choices()
        finally:
            self._quiet = False

    def _add_disk(self, disk) -> None:
        label = f"{disk.model} ({_size(disk.size)})"
        check = Gtk.CheckButton(label=label)
        a11y.name(check, label)
        check.connect("toggled", self._changed)
        self.disk_checks[disk.name] = check
        area = Gtk.DrawingArea()
        area.set_content_height(40)
        area.set_hexpand(True)
        a11y.name(area, label)
        area.set_draw_func(self._draw(disk))
        self._areas.append(area)
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        row.append(check)
        row.append(area)
        free = self._free.get(disk.name, 0)
        if free > 0:
            row.append(self._title_text(strings.t("disk_free", size=_size(free))))
        self.disk_list.append(row)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        panel.append(self._title_text(strings.t("disk_partitions")))
        for part in disk.partitions:
            panel.append(self._partition_row(part))
        self.disk_parts[disk.name] = panel
        self.reclaim.append(panel)

    def _partition_row(self, part) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text = f"{part.label or part.name}  {part.fstype}  {_size(part.size)}".replace("  ", " ")
        row.append(self._title_text(text))
        reason = Gtk.Label(xalign=0, wrap=True)
        reason.add_css_class("dim")
        reason.set_text(part.why_not)
        self.part_reason[part.name] = reason
        if part.shrinkable:
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, part.min_size, part.size, 1024 ** 2)
            scale.set_value(part.size)
            scale.set_hexpand(True)
            a11y.name(scale, strings.t("disk_shrink"))
            value = Gtk.Label(xalign=0)
            value.set_text(_size(part.size))
            self.shrink_values[part.name] = value
            scale.connect("value-changed", self._shrink_moved(part.name))
            self.shrink_scales[part.name] = scale
            row.append(scale)
            row.append(value)
        else:
            row.append(reason)
        if not part.protected:
            delete = Gtk.CheckButton(label=strings.t("disk_delete"))
            a11y.name(delete, strings.t("disk_delete"))
            delete.connect("toggled", self._delete_toggled(part.name))
            self.delete_checks[part.name] = delete
            row.append(delete)
        return row

    def _title_text(self, text) -> Gtk.Label:
        label = Gtk.Label(xalign=0)
        label.add_css_class("micro")
        label.set_text(text)
        return label

    def _shrink_moved(self, name):
        def moved(scale):
            self.shrink_values[name].set_text(_size(int(scale.get_value())))
            self._changed()
        return moved

    def _delete_toggled(self, name):
        def toggled(check):
            scale = self.shrink_scales.get(name)
            if scale is not None:
                scale.set_sensitive(not check.get_active())
            self._changed()
        return toggled

    def _draw(self, disk):
        def draw(_area, cr, width, height):
            pal = self._pal
            cr.set_source_rgb(*_rgb(pal["TILE"]))
            cr.rectangle(0, 0, width, height)
            cr.fill()
            total = float(disk.size) or 1.0
            x = 0.0
            for part in disk.partitions:
                span = width * part.size / total
                delete = self.delete_checks.get(part.name)
                if delete is not None and delete.get_active():
                    color = pal["PINK"]
                elif part.protected or part.bitlocker:
                    color = pal["GOLD"]
                elif part.shrinkable:
                    color = pal["ACCENT"]
                else:
                    color = pal["LINE2"]
                cr.set_source_rgb(*_rgb(color))
                cr.rectangle(x + 1, 1, max(span - 2, 1), height - 2)
                cr.fill()
                x += span
        return draw

    def _clear_choices(self) -> None:
        for check in self.disk_checks.values():
            check.set_active(False)
        for check in self.scenario_checks.values():
            check.set_active(False)
        self.encrypt.set_active(False)
        self.pass_one.set_text("")
        self.pass_two.set_text("")

    def _relanguage(self) -> None:
        """Draws the disk rows and their sentences again in the current language. The choices stay."""
        if self._inputs is None:
            return
        usable, devices, formats, shrink, refused = self._inputs
        self._disks = S.disks_from(devices, usable, formats=formats, shrinkable=shrink,
                                   min_sizes=self._min_sizes(formats), lang=strings.current(),
                                   probe_refused=refused)
        snap = self._snapshot()
        self._build(clear=False)
        self._restore(snap)
        self._sync_visibility()
        self._show_message()
        plan, passphrase = self._current()
        self._show_summary(plan, passphrase)

    def _snapshot(self) -> dict:
        return {"selected": self._selected(), "scenario": self._scenario(),
                "deleted": {n for n, c in self.delete_checks.items() if c.get_active()},
                "shrink": {n: scale.get_value() for n, scale in self.shrink_scales.items()},
                "encrypt": self.encrypt.get_active(),
                "pass": (self.pass_one.get_text(), self.pass_two.get_text())}

    def _restore(self, snap) -> None:
        self._quiet = True
        try:
            for name, check in self.disk_checks.items():
                check.set_active(name in snap["selected"])
            for key, check in self.scenario_checks.items():
                check.set_active(key == snap["scenario"])
            for name, check in self.delete_checks.items():
                check.set_active(name in snap["deleted"])
            for name, value in snap["shrink"].items():
                if name in self.shrink_scales:
                    self.shrink_scales[name].set_value(value)
            self.encrypt.set_active(snap["encrypt"])
            self.pass_one.set_text(snap["pass"][0])
            self.pass_two.set_text(snap["pass"][1])
        finally:
            self._quiet = False

    # --- the choices ----------------------------------------------------------------------------

    def _changed(self, *_args) -> None:
        if self._quiet:
            return
        self._notice = ""
        self._notice_text = ""
        self._refresh()

    def _selected(self) -> set:
        return {name for name, check in self.disk_checks.items() if check.get_active()}

    def _scenario(self):
        for key in S.SCENARIOS:
            if self.scenario_checks[key].get_active():
                return key
        return None

    def _current(self):
        """(plan, passphrase) from the widgets. The plan is None until a disk and a choice are made."""
        selected = self._selected()
        scenario = self._scenario()
        if not selected or scenario is None or self._fingerprint is None:
            return None, ""
        shrink, delete = {}, set()
        if scenario == "make-room":
            for disk in self._disks:
                if disk.name not in selected:
                    continue
                for part in disk.partitions:
                    box = self.delete_checks.get(part.name)
                    if box is not None and box.get_active():
                        delete.add(part.name)
                        continue
                    scale = self.shrink_scales.get(part.name)
                    if scale is not None and int(scale.get_value()) < part.size:
                        shrink[part.name] = int(scale.get_value())
        encrypt = self.encrypt.get_active()
        plan = S.Plan(scenario=scenario, disks=sorted(selected), shrink=shrink, delete=delete,
                      encrypt=encrypt, fingerprint=self._fingerprint)
        return plan, (self.pass_one.get_text() if encrypt else "")

    def _passphrase_ok(self) -> bool:
        if not self.encrypt.get_active():
            return True
        one = self.pass_one.get_text()
        return one == self.pass_two.get_text() and len(one) >= MIN_PASSPHRASE

    def _pass_problem(self) -> str:
        if not self.encrypt.get_active():
            return ""
        one, two = self.pass_one.get_text(), self.pass_two.get_text()
        if two and one != two:
            return strings.t("disk_pass_mismatch")
        if one and len(one) < MIN_PASSPHRASE:
            return strings.t("disk_pass_short")
        return ""

    def _free_for(self, plan) -> int:
        if plan.scenario == "whole":
            sizes = {d.name: d.size for d in self._disks}
            return sum(sizes[n] for n in plan.disks)
        free = sum(self._free.get(n, 0) for n in plan.disks)
        if plan.scenario == "make-room":
            parts = {p.name: p for d in self._disks for p in d.partitions}
            for name, new_size in plan.shrink.items():
                free += parts[name].size - new_size
            for name in plan.delete:
                free += parts[name].size
        return free

    def _blocking(self, plan) -> str:
        if self._required is None:
            return ""
        return plan.blocking(self._free_for(plan), self._required, lang=strings.current())

    @staticmethod
    def _key(plan, passphrase) -> tuple:
        digest = hashlib.sha256(passphrase.encode("utf-8")).hexdigest() if plan.encrypt else ""
        return (plan.scenario, tuple(plan.disks), tuple(sorted(plan.shrink.items())),
                tuple(sorted(plan.delete)), plan.encrypt, digest)

    # --- sending the choices to Anaconda --------------------------------------------------------

    def _refresh(self) -> None:
        self._sync_visibility()
        plan, passphrase = self._current()
        if plan is not None and S.plan_valid(plan, self._disks) and self._passphrase_ok():
            key = self._key(plan, passphrase)
            if key != self._applied and self._pending is None and not self._blocking(plan):
                self._send(plan, passphrase, key)
        self._show_message()
        self._show_summary(plan, passphrase)
        for area in self._areas:
            area.queue_draw()
        if self._app is not None:
            self._app.refresh()

    def _send(self, plan, passphrase, key) -> None:
        self._pending = key
        gen = self._gen
        calls = [("select_disks", (plan.disks,)), ("new_plan", (plan.mode(),))]
        self._run(gen, calls, lambda r: self._send_steps(gen, plan, passphrase, key, r[1]),
                  lambda msg: self._refused(gen, key, msg))

    def _send_steps(self, gen, plan, passphrase, key, path) -> None:
        calls = [("shrink", (path, name, plan.shrink[name])) for name in sorted(plan.shrink)]
        calls += [("remove", (path, name)) for name in sorted(plan.delete)]
        calls += [("set_encryption", (path, passphrase if plan.encrypt else None))]
        calls += [("apply", (path,))]
        self._run(gen, calls, lambda r: self._sent(gen, key, r[-1]),
                  lambda msg: self._refused(gen, key, msg))

    def _sent(self, gen, key, report) -> None:
        if gen != self._gen:
            return
        self._pending = None
        self._applied = key
        self._errors = list((report or {}).get("errors", []))
        self._answered()

    def _refused(self, gen, key, message) -> None:
        if gen != self._gen:
            return
        self._pending = None
        self._applied = key
        self._errors = [message]
        self._answered()

    def _answered(self) -> None:
        self._refresh()
        after, self._after_send = self._after_send, None
        if after is not None:
            after()

    def _run(self, gen, calls, done, refused) -> None:
        """Runs (name, args) calls in turn; done(results) when all have answered, refused(text) at
        the first refusal. Replies from an older load are dropped."""
        results = []

        def step(i):
            if gen != self._gen:
                return
            if i == len(calls):
                done(results)
                return
            name, args = calls[i]

            def answered(ok, result):
                if gen != self._gen:
                    return
                if not ok:
                    print(f"spark-install: disk call {name} refused: {result}", file=sys.stderr)
                    refused(str(result))
                    return
                results.append(result)
                step(i + 1)
            self._app.client.call(name, *args, done=answered)
        step(0)

    # --- what the page shows --------------------------------------------------------------------

    def _sync_visibility(self) -> None:
        selected = self._selected()
        self._quiet = True
        try:
            free_ok = any(self._free.get(n, 0) > 0 for n in selected)
            room_ok = any(not p.protected for d in self._disks if d.name in selected
                          for p in d.partitions)
            visible = {"whole": bool(selected), "free": bool(selected) and free_ok,
                       "make-room": bool(selected) and room_ok}
            for key, check in self.scenario_checks.items():
                check.set_visible(visible[key])
                if not visible[key] and check.get_active():
                    check.set_active(False)
            self.reclaim.set_visible(self._scenario() == "make-room")
            for name, panel in self.disk_parts.items():
                panel.set_visible(name in selected)
            self.encrypt_section.set_visible(bool(selected))
            self.bitlocker_box.set_visible(any(p.bitlocker for d in self._disks
                                               for p in d.partitions))
            self.encrypt_box.set_visible(self.encrypt.get_active())
            self.encrypt_warn.set_visible(self.encrypt.get_active())
        finally:
            self._quiet = False

    def _show_message(self) -> None:
        plan, passphrase = self._current()
        self.try_again_button.set_visible(self._notice in FAILED_NOTICES)
        text = (self._notice_text or strings.t(self._notice)) if self._notice else self._pass_problem()
        if not text and plan is not None and S.plan_valid(plan, self._disks):
            text = self._blocking(plan)
        if not text and plan is not None and self._errors:
            key = self._key(plan, passphrase) if self._passphrase_ok() else None
            if key == self._applied:
                text = " ".join(self._errors)
        self.message.set_text(text)
        self.message.set_visible(bool(text))

    def _show_summary(self, plan, passphrase) -> None:
        """The review sentences for the choice, destructive first, when the choice is valid and
        Anaconda has accepted it. The same sentences the Review page shows."""
        valid = plan is not None and S.plan_valid(plan, self._disks)
        accepted = valid and self._passphrase_ok() and self._key(plan, passphrase) == self._applied
        lines = S.review_lines(plan, self._disks, lang=strings.current()) if accepted else []
        self.summary.set_text("\n".join(text for _flag, text in lines))
        self.summary.set_visible(bool(lines))
