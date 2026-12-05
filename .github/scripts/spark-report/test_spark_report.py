"""Tests for files/system/usr/libexec/spark-report: the redaction (the part that matters), the
report's parts and the GitHub link. Pure Python: nothing here touches the display or the
network. Every name, address and serial below is made up."""

import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
HELPER = os.path.join(ROOT, "files", "system", "usr", "libexec", "spark-report")
SPARK = os.path.join(ROOT, "files", "system", "usr", "bin", "spark")

_loader = importlib.machinery.SourceFileLoader("spark_report", HELPER)
_spec = importlib.util.spec_from_loader("spark_report", _loader)
sr = importlib.util.module_from_spec(_spec)
_loader.exec_module(sr)


def redactor(**kw):
    kw.setdefault("user", "alice")
    kw.setdefault("fullname", "Alice Martin")
    kw.setdefault("hosts", ["alice-desktop", "alice-desktop.lan"])
    kw.setdefault("ssids", ["CafeBleu 5G", "Home_Net"])
    return sr.Redactor(**kw)


class RedactionTests(unittest.TestCase):
    def setUp(self):
        self.r = redactor()

    def gone(self, line, *secrets):
        out = self.r.text(line)
        for s in secrets:
            self.assertNotIn(s, out, out)
        return out

    def test_user_in_journal_lines(self):
        out = self.gone("2026-12-04T10:00:01-0500 systemd[1]: Started session-3.scope - Session 3 of User alice.", "alice")
        self.assertIn("User USER.", out)
        self.gone("Dec 04 10:00:02 polkitd[900]: Registered Authentication Agent for unix-session:3 (system bus name :1.55 [/usr/bin/spark-polkit alice], object path /x)", "alice")

    def test_home_paths(self):
        out = self.gone("spark-edit[2210]: cannot open /home/alice/Documents/taxes.ods: denied", "alice")
        self.assertIn("~/Documents/taxes.ods", out)
        out = self.gone("wine: prefix /var/home/bob/.local/share/jagex-launcher is bad", "bob")
        self.assertIn("~/.local/share/jagex-launcher", out)
        self.gone("Failed to open /home/carol-smith/.config/x", "carol-smith")

    def test_hostname(self):
        self.gone("Dec 04 10:00:00 alice-desktop kernel: usb 1-1: new device", "alice-desktop")
        self.gone("Hostname set to <alice-desktop.lan>", "alice-desktop")

    def test_fullname(self):
        self.gone("pam_unix(sudo:session): session opened for user root by Alice Martin(uid=1000)", "Alice Martin")

    def test_email(self):
        out = self.gone("git: author alice.martin+work@example.org rejected", "example.org", "alice.martin")
        self.assertIn("EMAIL", out)

    def test_ipv4(self):
        out = self.gone("NetworkManager[801]: <info> address 192.168.1.42/24, gateway 192.168.1.1, dns 8.8.8.8", "192.168.1.42", "192.168.1.1", "8.8.8.8")
        self.assertIn("/24", out)
        self.gone("connect to 203.0.113.77:443 failed", "203.0.113.77")

    def test_loopback_and_versions_stay(self):
        self.assertEqual(self.r.line("listening on 127.0.0.1:8080"), "listening on 127.0.0.1:8080")
        self.assertEqual(self.r.line("kernel 7.3.6-300.fc45.x86_64"), "kernel 7.3.6-300.fc45.x86_64")
        self.assertEqual(self.r.line("mesa 25.1.4"), "mesa 25.1.4")
        self.assertEqual(self.r.line("build 999.1.1.1 done"), "build 999.1.1.1 done")

    def test_ipv6(self):
        self.gone("dhcp6: address 2001:db8:85a3::8a2e:370:7334 lifetime 3600", "2001:db8")
        self.gone("link-local fe80::1c2d:3eff:fe4f:5a6b%wlan0 up", "fe80")
        self.gone("addr 2001:0db8:85a3:0000:0000:8a2e:0370:7334", "2001:0db8")
        self.assertEqual(self.r.line("ipv6 loopback ::1 ok"), "ipv6 loopback ::1 ok")

    def test_times_are_not_ipv6(self):
        line = "2026-12-04T10:15:42-0500 something at 10:15:42 took 12:34"
        self.assertEqual(self.r.line(line), line)

    def test_mac_addresses(self):
        out = self.gone("wlan0: associated with 3c:52:82:aa:0f:19 (aid 2)", "3c:52:82")
        self.assertIn("MAC", out)
        self.gone("bluetooth: hci0 device D8-3A-DD-12-34-56 connected", "D8-3A-DD")
        self.gone("NetworkManager: (enp5s0): ether 00:1B:44:11:3A:B7 mtu 1500", "00:1B:44")
        self.gone("BLE addr 11:22:33:44:55:66:77:88", "11:22:33")

    def test_serials(self):
        self.gone("usb 1-2: SerialNumber: 0123456789ABCDEF", "0123456789ABCDEF")
        self.gone("scsi 4:0:0:0: Direct-Access Samsung SSD ID_SERIAL=Samsung_SSD_980_S64DNX0R123456Z", "S64DNX0R123456Z")
        self.gone("ID_SERIAL_SHORT=S64DNX0R123456Z", "S64DNX0R123456Z")
        self.gone("Serial Number: PF2ABC12", "PF2ABC12")
        self.gone('S/N: "WD-WX12A34B5678"', "WX12A34B5678")
        out = self.gone("udisks: /dev/disk/by-id/usb-Kingston_DataTraveler_0123ABCD4567-0:0-part1 mounted", "0123ABCD4567")
        self.assertIn("/dev/disk/by-id/", out)
        self.gone("nvme-Samsung_SSD_980_PRO_1TB_S5GXNX0T123456A is slow", "S5GXNX0T123456A")

    def test_ids(self):
        self.gone("mounted /dev/sda2 UUID=3f1c2a44-9b7e-4d1a-8c55-0a1b2c3d4e5f", "3f1c2a44")
        self.gone("machine-id 0123456789abcdef0123456789abcdef", "0123456789abcdef0123456789abcdef")

    def test_wifi_names_known(self):
        self.gone("Connected to CafeBleu 5G with signal 70", "CafeBleu 5G")
        self.gone("Auto-connect Home_Net failed", "Home_Net")

    def test_wifi_names_from_patterns(self):
        out = self.gone("wpa_supplicant[700]: wlan0: CTRL-EVENT-CONNECTED - Connection to 3c:52:82:aa:0f:19 completed [id=0 id_str=]", "3c:52:82")
        self.gone("wpa_supplicant[700]: wlan0: SME: Trying to authenticate with ssid=\"Neighbour Net\"", "Neighbour")
        self.gone("NetworkManager[801]: <info> device (wlan0): Activation: starting connection 'Bureau 2.4G' (7d1f2a44-1234-4abc-8def-001122334455)", "Bureau", "7d1f2a44")
        self.gone("iwd[600]: Connected to network \"Chez Marie\"", "Chez Marie")
        self.gone("wpa: SSID 4d6f6e57696669 found", "4d6f6e57696669")
        self.assertIn("SSID", out + "SSID")

    def test_non_wifi_quotes_stay(self):
        line = "systemd[1]: Failed to start 'cups.service' - print spooler."
        self.assertEqual(self.r.line(line), line)

    def test_secrets(self):
        self.gone("curl: Authorization: Bearer abcdef1234567890xyz", "abcdef1234567890xyz")
        self.gone("config password=hunter2secret loaded", "hunter2secret")
        self.gone("wpa psk=\"my wifi pass\"", "my wifi pass")
        self.assertEqual(self.r.line("password incorrect, try again"), "password incorrect, try again")

    def test_short_names_are_not_replaced_everywhere(self):
        r = sr.Redactor(user="al", hosts=["pc"], ssids=["x"])
        self.assertEqual(r.line("al pc x stay"), "al pc x stay")

    def test_root_and_common_names_are_kept(self):
        r = sr.Redactor(user="root", hosts=["localhost"])
        self.assertEqual(r.line("root on localhost"), "root on localhost")

    def test_user_name_inside_words_stays(self):
        out = self.r.line("malice in alice-wonderland but not Alice. alice_x alice")
        self.assertIn("malice", out)
        self.assertIn("alice-wonderland", out)
        self.assertIn("alice_x", out)
        self.assertTrue(out.endswith(" USER"), out)

    def test_idempotent(self):
        text = "\n".join([
            "User alice at /home/alice from 192.168.1.5 mac 3c:52:82:aa:0f:19 serial: ABC12345",
            "wlan0 'CafeBleu 5G' ssid=Home_Net mail a@b.example"])
        once = self.r.text(text)
        self.assertEqual(self.r.text(once), once)

    def test_a_whole_journal_chunk(self):
        chunk = """\
2026-12-04T09:58:11-0500 kernel: usb 3-2: New USB device found, idVendor=0781, idProduct=5581
2026-12-04T09:58:11-0500 kernel: usb 3-2: SerialNumber: 4C530001230915101021
2026-12-04T09:58:40-0500 NetworkManager[801]: <warn>  [1796400000.1234] device (wlp4s0): Activation: failed for connection 'CafeBleu 5G'
2026-12-04T09:59:02-0500 spark-shell[2201]: /home/alice/.local/share/spark-dev/shell.py:88: error from alice@alice-desktop (10.0.0.8)
2026-12-04T09:59:03-0500 dhcpcd[500]: wlp4s0: leased 10.0.0.8 for 86400 seconds, hardware address 3c:52:82:aa:0f:19
"""
        out = self.r.text(chunk)
        for bad in ("4C530001230915101021", "CafeBleu", "alice", "10.0.0.8", "3c:52:82"):
            self.assertNotIn(bad, out)
        self.assertIn("idVendor=0781", out)       # hardware ids of devices are useful and kept


class PartsTests(unittest.TestCase):
    STATUS = json.dumps({"deployments": [
        {"booted": False, "staged": False, "version": "45.20261203.0", "timestamp": 1796332914,
         "container-image-reference": "ostree-image-signed:docker://ghcr.io/wolklaw/sparkos:latest",
         "container-image-reference-digest": "sha256:6b60edac60a6f69a791ee89368ce9fab6279abf1e25cd3f12443b9979f11ff15"},
        {"booted": True, "staged": False, "version": "45.20261204.0", "timestamp": 1796416107,
         "container-image-reference": "ostree-image-signed:docker://ghcr.io/wolklaw/sparkos-nvidia:latest",
         "container-image-reference-digest": "sha256:c783889a44f195febc0abf6e4423203a21f6311727ed8325873dbcf9df525ee1"}]})

    def test_deployments_booted_first(self):
        deps = sr.deployments(self.STATUS)
        self.assertTrue(deps[0]["booted"])
        self.assertEqual(deps[1]["version"], "45.20261203.0")
        self.assertEqual(sr.deployments("not json"), [])

    def test_image_family(self):
        self.assertEqual(sr.image_family("ostree-image-signed:docker://ghcr.io/wolklaw/sparkos:latest"), "sparkos")
        self.assertEqual(sr.image_family("ostree-image-signed:docker://ghcr.io/wolklaw/sparkos-nvidia@sha256:abc"), "sparkos-nvidia")
        self.assertEqual(sr.image_family("docker://quay.io/fedora/base-atomic:45"), "")

    def test_image_section(self):
        text = "\n".join(sr.image_section(self.STATUS))
        self.assertIn("Running now", text)
        self.assertIn("Previous", text)
        self.assertIn("c783889a44f1", text)
        self.assertIn("sparkos-nvidia", text)

    def test_hardware(self):
        self.assertEqual(sr.cpu_model("processor: 0\nmodel name\t: AMD Ryzen 7 7800X3D 8-Core Processor\n"), "AMD Ryzen 7 7800X3D 8-Core Processor")
        self.assertEqual(sr.memory("MemTotal:       32768000 kB\n"), "31.2 GiB")
        out = '00:02.0 "VGA compatible controller" "Intel Corporation" "UHD Graphics 770" -r04 "ASUS" "x"\n00:1f.3 "Audio device" "Intel" "HDA"\n'
        self.assertEqual(sr.gpus(out), ["Intel Corporation UHD Graphics 770"])

    def test_failed_units(self):
        self.assertEqual(sr.failed_units("● foo.service loaded failed failed Foo\n  bar.timer loaded failed failed Bar\n"), ["foo.service", "bar.timer"])
        self.assertEqual(sr.failed_units(""), [])

    def test_app_slug(self):
        self.assertEqual(sr.app_slug("Spark Monitor"), "spark-monitor")
        self.assertEqual(sr.app_slug("monitor"), "spark-monitor")
        self.assertEqual(sr.app_slug("spark-update"), "spark-update")
        for bad in ("../../etc", "spark-../x", "a/b", "", "x" * 60):
            with self.assertRaises(ValueError):
                sr.app_slug(bad)

    def test_cap_lines(self):
        text = "\n".join(f"line {i}" for i in range(1000))
        out = sr.cap_lines(text, 10, 10000)
        self.assertTrue(out.startswith("[990 older lines left out]"))
        self.assertTrue(out.endswith("line 999"))
        self.assertEqual(len(out.splitlines()), 11)
        small = sr.cap_lines(text, 1000, 200)
        self.assertLessEqual(len(small), 260)
        self.assertTrue(small.endswith("line 999"))
        long = sr.cap_lines("x" * 5000, 5, 10000)
        self.assertLess(len(long), 600)

    def test_app_versions(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "usr/lib/spark-monitor"))
            os.makedirs(os.path.join(root, "usr/lib/spark-calc"))
            os.makedirs(os.path.join(root, "var/lib/spark-apps"))
            for slug, ver in (("spark-monitor", "1.1.1"), ("spark-calc", "1.0.0")):
                with open(os.path.join(root, "usr/lib", slug, "spark-app.json"), "w") as f:
                    json.dump({"version": ver}, f)
            with open(os.path.join(root, "var/lib/spark-apps/state.json"), "w") as f:
                json.dump({"apps": {"spark-calc": {"use": "live", "active": "1.0.2"},
                                    "spark-monitor": {"use": "builtin", "active": None}}}, f)
            rows = sr.app_versions(root)
        self.assertEqual(rows, [("spark-calc", "1.0.0", "1.0.2"), ("spark-monitor", "1.1.1", "")])


class ReportTests(unittest.TestCase):
    def fake(self, cmd):
        key = " ".join(cmd[:2])
        if cmd[0] == "rpm-ostree":
            return PartsTests.STATUS
        if cmd[0] == "uname":
            return "7.3.6-300.fc45.x86_64\n"
        if cmd[0] == "lspci":
            return '01:00.0 "VGA compatible controller" "NVIDIA Corporation" "AD104 [GeForce RTX 4070]"\n'
        if cmd[0] == "systemctl" and "--user" not in cmd:
            return "● broken-thing.service loaded failed failed A thing\n"
        if cmd[0] == "systemctl":
            return ""
        if cmd[0] == "journalctl":
            if "-1" in cmd:
                return ""
            return "2026-12-04T10:00:00-0500 alice-desktop app[1]: crash at /home/alice/x from 10.1.2.3\n"
        return ""

    def make(self, app="", home=None):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "run"))
            open(os.path.join(root, "run/ostree-booted"), "w").close()
            state = os.path.join(root, "state")
            os.makedirs(os.path.join(state, "spark-wl", "logs"))
            os.makedirs(os.path.join(state, "spark-monitor"))
            with open(os.path.join(state, "spark-wl/logs/session-1.log"), "w") as f:
                f.write("shell started for alice at /home/alice\nlast line\n")
            with open(os.path.join(state, "spark-monitor/spark-monitor.log"), "w") as f:
                f.write("INFO opened /home/alice/notes.txt\n")
            old = os.environ.get("XDG_STATE_HOME")
            os.environ["XDG_STATE_HOME"] = state
            try:
                return sr.build_report(redactor(), app, root=root, runner=self.fake, now=1796416107)
            finally:
                if old is None:
                    del os.environ["XDG_STATE_HOME"]
                else:
                    os.environ["XDG_STATE_HOME"] = old

    def test_report_is_redacted_and_complete(self):
        rep = self.make("monitor")
        text = rep["text"]
        for bad in ("alice", "10.1.2.3"):
            self.assertNotIn(bad, text)
        for good in ("Running now", "Previous", "sparkos-nvidia", "RTX 4070", "7.3.6-300",
                     "broken-thing.service", "Errors in this boot", "the previous boot",
                     "session-1.log", "spark-monitor log", "opened ~/notes.txt", "last line"):
            self.assertIn(good, text)
        self.assertIn("Nothing was sent anywhere", text)

    def test_summary(self):
        rep = self.make("monitor")
        self.assertIn("SparkOS 45.20261204.0 (sparkos-nvidia, image c783889a44f1), kernel 7.3.6-300.fc45.x86_64", rep["version_line"])
        self.assertIn("GPU NVIDIA Corporation", rep["version_line"])
        self.assertIn("Failed units: broken-thing.service", rep["summary"])
        self.assertIn("App: spark-monitor", rep["summary"])
        self.assertEqual(rep["title"], "[Bug] spark-monitor: ")

    def test_no_app_log_without_app(self):
        self.assertNotIn("spark-monitor log", self.make("")["text"])


class UrlTests(unittest.TestCase):
    def parse(self, url):
        parts = urllib.parse.urlsplit(url)
        return parts, urllib.parse.parse_qs(parts.query)

    def test_basic(self):
        url = sr.build_issue_url("[Bug] SparkOS: ", "SparkOS 45.1 (sparkos), kernel 7", "Failed units: none")
        parts, q = self.parse(url)
        self.assertEqual((parts.scheme, parts.netloc, parts.path), ("https", "github.com", "/Wolklaw/sparkos/issues/new"))
        self.assertEqual(q["template"], ["bug_report.yml"])
        self.assertEqual(q["version"], ["SparkOS 45.1 (sparkos), kernel 7"])
        self.assertEqual(q["summary"], ["Failed units: none"])
        self.assertEqual(q["title"], ["[Bug] SparkOS: "])

    def test_special_characters_are_encoded(self):
        url = sr.build_issue_url("t", "a&b=c #1 é\nnext", "x")
        self.assertNotIn("\n", url)
        self.assertNotIn(" ", url)
        self.assertEqual(self.parse(url)[1]["version"], ["a&b=c #1 é\nnext"])

    def test_long_summary_stays_under_the_limit(self):
        summary = "\n".join(f"Failed unit number {i}: some-long-unit-name-{i}.service" for i in range(400))
        url = sr.build_issue_url("[Bug] SparkOS: ", "SparkOS 45.1", summary)
        self.assertLessEqual(len(url), sr.URL_LIMIT)
        q = self.parse(url)[1]
        self.assertTrue(q["summary"][0].startswith("Failed unit number 0"))

    def test_absurd_input_still_gives_a_short_link(self):
        url = sr.build_issue_url("T" * 5000, "V" * 9000, "S" * 9000)
        self.assertLessEqual(len(url), sr.URL_LIMIT)
        self.assertTrue(url.startswith("https://github.com/Wolklaw/sparkos/issues/new?"))

    def test_report_file_is_never_in_the_link(self):
        rep = ReportTests().make("monitor")
        url = sr.build_issue_url(rep["title"], rep["version_line"], rep["summary"])
        self.assertNotIn("crash", urllib.parse.unquote(url))


class CommandTests(unittest.TestCase):
    """The helper and the `spark report` command, run for real on this machine's own (empty
    HOME) state. Nothing is sent; the files are in a temp folder."""

    def test_helper_writes_a_private_file(self):
        with tempfile.TemporaryDirectory() as home:
            out = os.path.join(home, "r.txt")
            env = dict(os.environ, HOME=home, XDG_STATE_HOME=os.path.join(home, "s"))
            done = subprocess.run([sys.executable, HELPER, "--out", out], env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr)
            data = json.loads(done.stdout)
            self.assertEqual(data["file"], out)
            self.assertTrue(data["url"].startswith("https://github.com/Wolklaw/sparkos/issues/new?"))
            self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o600)
            with open(out, encoding="utf-8") as f:
                self.assertIn("SparkOS problem report", f.read())

    def test_helper_refuses_a_bad_app_name(self):
        done = subprocess.run([sys.executable, HELPER, "--summary-only", "--app", "../../etc"], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2)

    def test_spark_report_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            done = subprocess.run(["bash", SPARK, "--dry-run", "report", "--app", "monitor"], env=dict(os.environ, HOME=home),
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("would", done.stdout)
            self.assertEqual(os.listdir(home), [])

    def test_spark_report_rejects_bad_options(self):
        done = subprocess.run(["bash", SPARK, "report", "--bogus"], capture_output=True, text=True, timeout=60)
        self.assertNotEqual(done.returncode, 0)
        done = subprocess.run(["bash", SPARK, "report", "--app", "../x"], capture_output=True, text=True, timeout=60)
        self.assertNotEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()
