"""The Welcome, Keyboard and Time zone pages, and the Account and Look pages: each one against a
fake client (the backend's answers are the test's own) and a fake window."""

import json
import os
import shutil
import tempfile
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import Gtk

import a11y
from sparkinstall import look, strings
from sparkinstall.pages import account, keyboard, timezone, welcome
from sparkinstall.pages import look as look_page


class FakeClient:
    def __init__(self, answers=None):
        self.answers = answers or {}
        self.calls = []

    def on_event(self, kind, cb):
        pass

    def call(self, name, *args, done, timeout_s=None):
        self.calls.append((name, args))
        bad = fakes.refused(name, args)
        if bad:
            done(False, bad)
            return
        answer = self.answers.get(name, (True, None))
        if callable(answer):
            answer = answer(*args)
        if isinstance(answer, tuple):
            done(*answer)
        else:
            done(True, answer)     # a bare value is a reply that worked


class FakeApp:
    def __init__(self, client):
        self.client = client
        self.failure = None
        self.nexts = 0
        self.refreshes = 0
        self.quits = 0

    def refresh(self):
        self.refreshes += 1

    def next(self):
        self.nexts += 1

    def back(self):
        pass

    def fail(self, message, log_paths=None):
        self.failure = (message, log_paths or [])

    def quit(self):
        self.quits += 1


class Probe:
    """The start checks as Welcome asks them."""

    def __init__(self, uefi=True, memory=True, bitlocker=()):
        self._uefi = uefi
        self._memory = memory
        self._bitlocker = list(bitlocker)
        self.off = False

    def uefi(self):
        return self._uefi

    def memory_ok(self):
        return self._memory

    def bitlocker(self):
        return list(self._bitlocker)

    def poweroff(self):
        self.off = True


class GtkCase(unittest.TestCase):
    def setUp(self):
        if Gtk.init_check() is False:
            self.skipTest("no display")
        self.tmp = tempfile.mkdtemp(prefix="spark-pages-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pick_file(self, data):
        path = os.path.join(self.tmp, "pick.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path


LANGUAGES = [
    {"language-id": "en", "english-name": "English", "native-name": "English"},
    {"language-id": "de", "english-name": "German", "native-name": "Deutsch"},
]


class Welcome(GtkCase):
    def page(self, probe=None, answers=None, pick=None, spawn=None, watch=None):
        answers = {"languages": LANGUAGES, **(answers or {})}
        client = FakeClient(answers)
        app = FakeApp(client)
        path = self.pick_file(pick or {"reason": "Graphics: Intel", "image": "x", "ref": "y"})
        page = welcome.Welcome(probe=probe or Probe(), pick_path=path,
                               spawn=spawn or (lambda argv: None), watch=watch or (lambda pid, cb: 0))
        page.enter(app)
        return page, app, client

    def test_welcome_shows_pick_reason(self):
        page, _app, _client = self.page(pick={"reason": "NVIDIA card: nvidia image", "image": "n"})
        self.assertIn("NVIDIA card: nvidia image", page.reason.get_text())

    def test_welcome_blocks_without_uefi_and_shuts_down(self):
        probe = Probe(uefi=False)
        page, _app, _client = self.page(probe=probe)
        self.assertTrue(page.blocked())
        self.assertIn(strings.t("welcome_no_uefi"), page.blocker.get_text())
        page.shutdown.emit("clicked")
        self.assertTrue(probe.off)

    def test_welcome_blocks_low_memory(self):
        page, _app, _client = self.page(probe=Probe(memory=False))
        self.assertTrue(page.blocked())
        self.assertIn(strings.t("welcome_low_memory"), page.blocker.get_text())

    def test_welcome_is_not_blocked_on_a_good_computer(self):
        page, _app, _client = self.page(probe=Probe())
        self.assertFalse(page.blocked())
        self.assertTrue(page.can_next())

    def test_welcome_warns_bitlocker_and_still_goes_on(self):
        page, _app, _client = self.page(probe=Probe(bitlocker=["nvme0n1p3"]))
        self.assertFalse(page.blocked())
        self.assertTrue(page.can_next())
        self.assertTrue(page.bitlocker.get_visible())
        self.assertIn(strings.t("welcome_bitlocker_title"), page.bitlocker_text.get_text())
        for line in ("welcome_bitlocker_a", "welcome_bitlocker_b", "welcome_bitlocker_c"):
            self.assertIn(strings.t(line), page.bitlocker_text.get_text())

    def test_welcome_without_bitlocker_hides_the_warning(self):
        page, _app, _client = self.page(probe=Probe())
        self.assertFalse(page.bitlocker.get_visible())
        self.assertFalse(page.shutdown.get_visible())

    def test_bitlocker_warning_offers_shut_down(self):
        probe = Probe(bitlocker=["nvme0n1p3"])
        page, _app, _client = self.page(probe=probe)
        self.assertTrue(page.bitlocker.get_visible())
        self.assertTrue(page.shutdown.get_visible())
        page.shutdown.emit("clicked")
        self.assertTrue(probe.off)

    def test_welcome_language_sets_locale(self):
        answers = {"locales": lambda lang: [{"locale-id": "de_DE.UTF-8", "english-name": "German"}]
                   if lang == "de" else [], "set_language": (True, None)}
        page, _app, client = self.page(answers=answers)
        page.language.set_selected(page.language_ids.index("de"))
        self.assertIn(("set_language", ("de_DE.UTF-8",)), client.calls)

    def test_welcome_gparted_rescans_when_it_closes(self):
        spawned = []
        watched = {}

        def spawn(argv):
            spawned.append(argv)
            return type("Proc", (), {"pid": 4242})()

        def watch(pid, cb):
            watched["pid"] = pid
            watched["cb"] = cb
            return 0
        page, _app, client = self.page(spawn=spawn, watch=watch)
        page.gparted.emit("clicked")
        self.assertEqual(spawned, [["pkexec", "gparted"]])
        self.assertEqual(watched["pid"], 4242)
        self.assertNotIn(("scan", ()), client.calls)
        watched["cb"](4242, 0)
        self.assertIn(("scan", ()), client.calls)


class Keyboard(GtkCase):
    LAYOUTS = [{"layout-id": "us", "description": "English (US)"},
               {"layout-id": "de", "description": "German"}]

    def page(self, answers=None):
        client = FakeClient({"keyboard_layouts": self.LAYOUTS, **(answers or {})})
        app = FakeApp(client)
        conf = os.path.join(self.tmp, "compositor.conf")
        reloads = []
        page = keyboard.Keyboard(conf_path=conf, reload=lambda: reloads.append(True))
        page.enter(app)
        return page, client, conf, reloads

    def test_keyboard_applies_live(self):
        page, client, conf, reloads = self.page({"set_layouts": (True, None)})
        page.layout.set_selected(page.layout_ids.index("de"))
        self.assertIn(("set_layouts", (["de"],)), client.calls)
        with open(conf, encoding="utf-8") as f:
            self.assertIn("keyboard layout=de variant=", f.read())
        self.assertEqual(reloads, [True])

    def test_keyboard_keeps_the_other_compositor_lines(self):
        conf = os.path.join(self.tmp, "compositor.conf")
        with open(conf, "w", encoding="utf-8") as f:
            f.write("cursor theme=x size=24\nkeyboard layout=us variant=\n")
        client = FakeClient({"keyboard_layouts": self.LAYOUTS, "set_layouts": (True, None)})
        page = keyboard.Keyboard(conf_path=conf, reload=lambda: None)
        page.enter(FakeApp(client))
        page.layout.set_selected(page.layout_ids.index("de"))
        with open(conf, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertIn("cursor theme=x size=24", lines)
        self.assertEqual(sum(1 for line in lines if line.startswith("keyboard ")), 1)

    def test_keyboard_refused_by_the_backend_writes_nothing(self):
        page, _client, conf, reloads = self.page({"set_layouts": (False, "no such layout")})
        page.layout.set_selected(page.layout_ids.index("de"))
        self.assertFalse(os.path.exists(conf))
        self.assertEqual(reloads, [])
        self.assertTrue(page.message.get_visible())

    def test_keyboard_variant_is_split_from_the_layout(self):
        self.assertEqual(keyboard.split_layout("fr (bepo)"), ("fr", "bepo"))
        self.assertEqual(keyboard.split_layout("de"), ("de", ""))


class Timezone(GtkCase):
    ZONES = {"Europe": ["Paris", "Berlin"], "America": ["New_York"]}

    def page(self):
        client = FakeClient({"timezones": self.ZONES, "set_timezone": (True, None)})
        page = timezone.Timezone()
        page.enter(FakeApp(client))
        return page, client

    def test_timezone_search(self):
        page, _client = self.page()
        self.assertEqual(page.matches("paris"), ["Europe/Paris"])
        self.assertEqual(page.matches("new york"), ["America/New_York"])
        self.assertEqual(len(page.matches("")), 3)

    def test_timezone_choice_is_saved(self):
        page, client = self.page()
        page.choose("Europe/Paris")
        self.assertIn(("set_timezone", ("Europe/Paris",)), client.calls)


class AccountRules(unittest.TestCase):
    def test_a_good_account_has_no_errors(self):
        self.assertEqual(account.account_errors("Élodie Test", "etest", "correct horse",
                                                "correct horse"), [])

    def test_the_full_name_is_required(self):
        self.assertEqual(account.account_errors("  ", "etest", "correct horse", "correct horse"),
                         ["account_err_name"])

    def test_the_user_name_starts_with_a_letter_and_is_lowercase(self):
        for bad in ("1abc", "Root", "a b", "-x", "é"):
            self.assertEqual(account.account_errors("A", bad, "correct horse", "correct horse"),
                             ["account_err_user"], bad)

    def test_reserved_user_names_are_refused(self):
        for name in ("root", "daemon", "liveuser", "systemd-x"):
            self.assertEqual(account.account_errors("A", name, "correct horse", "correct horse"),
                             ["account_err_reserved"], name)

    def test_the_password_has_a_minimum_of_eight(self):
        self.assertEqual(account.account_errors("A", "ok", "1234567", "1234567"),
                         ["account_err_short"])
        self.assertEqual(account.account_errors("A", "ok", "12345678", "12345678"), [])

    def test_the_two_passwords_must_match(self):
        self.assertEqual(account.account_errors("A", "ok", "correct horse", "correct hors"),
                         ["account_err_mismatch"])


class AccountPage(GtkCase):
    def page(self, answers=None):
        client = FakeClient({"guess_username": lambda name: "etest", "set_user": (True, None),
                             **(answers or {})})
        app = FakeApp(client)
        page = account.Account()
        page.enter(app)
        return page, app, client

    def fill(self, page, name="Élodie Test", user=None, password="correct horse",
             confirm="correct horse"):
        page.full_name.set_text(name)
        if user is not None:
            page.user.set_text(user)
        page.password.set_text(password)
        page.confirm.set_text(confirm)

    def test_the_user_name_is_guessed_from_the_full_name(self):
        page, _app, client = self.page()
        page.full_name.set_text("Élodie Test")
        self.assertIn(("guess_username", ("Élodie Test",)), client.calls)
        self.assertEqual(page.user.get_text(), "etest")

    def test_a_typed_user_name_is_not_overwritten(self):
        page, _app, _client = self.page()
        page.user.set_text("mine")
        page.full_name.set_text("Élodie Test")
        self.assertEqual(page.user.get_text(), "mine")

    def test_next_waits_for_valid_fields(self):
        page, _app, _client = self.page()
        self.assertFalse(page.can_next())
        self.fill(page, confirm="correct hors")
        self.assertFalse(page.can_next())
        self.assertIn(strings.t("account_err_mismatch"), page.message.get_text())
        self.fill(page)
        self.assertTrue(page.can_next())

    def test_the_account_is_sent_with_the_plain_password(self):
        page, app, client = self.page()
        self.fill(page)
        self.assertFalse(page.leave(app))
        self.assertIn(("set_user", ("Élodie Test", "etest", "correct horse")), client.calls)
        self.assertEqual(app.nexts, 1)

    def test_the_backend_refusal_keeps_the_page(self):
        page, app, _client = self.page({"set_user": (False, "The user name is reserved.")})
        self.fill(page)
        self.assertFalse(page.leave(app))
        self.assertEqual(app.nexts, 0)
        self.assertIn("The user name is reserved.", page.message.get_text())


class LookPage(GtkCase):
    def page(self, environ):
        app = FakeApp(FakeClient({"set_look": (True, None)}))
        page = look_page.LookPage(environ=environ)
        page.enter(app)
        return page, app

    def test_look_page_applies_live(self):
        env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
               "SPARK_APPEARANCE_SYSTEM": os.path.join(self.tmp, "system.json")}
        page, app = self.page(env)
        page.theme.set_selected(1)
        self.assertIn(("set_look", ("light", True)), app.client.calls)
        page.glitch.set_active(False)
        self.assertIn(("set_look", ("light", False)), app.client.calls)
        with open(a11y.appearance_path(env), encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["theme"], "light")
        self.assertFalse(saved["glitch"])

    def test_the_page_starts_on_the_saved_look_and_saves_nothing(self):
        env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
               "SPARK_APPEARANCE_SYSTEM": os.path.join(self.tmp, "system.json")}
        page, app = self.page(env)
        self.assertEqual(page.theme.get_selected(), 0)
        self.assertTrue(page.glitch.get_active())
        self.assertEqual([c for c in app.client.calls if c[0] == "set_look"], [])


if __name__ == "__main__":
    unittest.main()


class InstallerLanguage(GtkCase):
    """The installer's own EN/FR switch (on Welcome) re-renders every page's text: titles, labels,
    buttons and sentences. The system language dropdown is separate."""

    def setUp(self):
        super().setUp()
        strings.set_language("en")

    def tearDown(self):
        strings.set_language(None)
        strings.retranslate()
        super().tearDown()

    def test_switch_relabels_two_pages_and_a_button(self):
        from sparkinstall.pages import account, failed, timezone
        acc, tz, fail = account.Account(), timezone.Timezone(), failed.Failed()
        self.assertEqual(acc.intro.get_text(), strings.t("account_intro", "en"))
        strings.set_language("fr")
        strings.retranslate()
        self.assertEqual(acc.intro.get_text(), strings.t("account_intro", "fr"))
        self.assertEqual(tz.intro.get_text(), strings.t("timezone_intro", "fr"))
        self.assertEqual(fail.close_button.get_label(), strings.t("failed_close", "fr"))
        self.assertNotEqual(tz.intro.get_text(), strings.t("timezone_intro", "en"))
        strings.set_language("en")
        strings.retranslate()
        self.assertEqual(tz.intro.get_text(), strings.t("timezone_intro", "en"))

    def test_welcome_switch_relabels_and_leaves_the_system_language(self):
        probe = Probe()
        page, _app, client = Welcome.page(self, probe=probe)
        target = 1 if strings.current() == "en" else 0
        page.installer_language.set_selected(target)
        self.assertEqual(strings.current(), "fr" if target == 1 else "en")
        self.assertEqual(page.intro.get_text(), strings.t("welcome_intro", strings.current()))
        self.assertEqual(page.gparted.get_label(), strings.t("welcome_gparted", strings.current()))
        self.assertEqual([c[0] for c in client.calls if c[0] in ("set_language", "locales")], [])


class SmallFixes(GtkCase):
    def test_system_accounts_are_reserved(self):
        for user in ("adm", "operator", "shutdown", "halt", "ftp", "gdm"):
            self.assertIn("account_err_reserved",
                          account.account_errors("Test", user, "correct horse", "correct horse"), user)

    def test_compositor_write_failure_is_said(self):
        client = FakeClient({"keyboard_layouts": Keyboard.LAYOUTS})
        blocker = os.path.join(self.tmp, "blocked")   # a file where the config directory should be
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("")
        page = keyboard.Keyboard(conf_path=os.path.join(blocker, "compositor.conf"),
                                 reload=lambda: None)
        page.enter(FakeApp(client))
        page._layout_set("us", True, None)
        self.assertTrue(page.message.get_visible())
        self.assertEqual(page.message.get_text(), strings.t("keyboard_write_failed"))
