"""The live ISO runs Spark Install, not the old installer (Spark Install, Task 8). No ISO is built
here: these check the files that make it, and run the two session scripts with stubs.

Run: python3 -I -m unittest discover -s installer/tests -v"""

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.dirname(HERE)
REPO = os.path.dirname(INSTALLER)
SHARED = os.path.join(INSTALLER, "system_files", "shared")
SPARK_INSTALL = os.path.join(INSTALLER, "spark-install")
SCRATCH_ROOT = os.path.join(HERE, ".scratch-live-session")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def scratch():
    os.makedirs(SCRATCH_ROOT, exist_ok=True)
    return tempfile.mkdtemp(dir=SCRATCH_ROOT)


def stub(path, body):
    with open(path, "w", encoding="utf-8") as f:
        f.write("#!/bin/bash\n" + body)
    os.chmod(path, 0o755)


def hook_install_lines():
    """The dnf install commands in the postrootfs hook (their continuation lines included)."""
    lines = read(INSTALLER, "titanoboa_hook_postrootfs.sh").splitlines()
    out, current = [], None
    for line in lines:
        if current is None and re.search(r"\bdnf\b.*\binstall\b", line):
            current = []
        if current is not None:
            current.append(line)
            if not line.rstrip().endswith("\\"):
                out.append(" ".join(current))
                current = None
    return out


RULE = "usr/lib/udev/rules.d/99-spark-install-no-automount.rules"


class TestNoAutomount(unittest.TestCase):
    """The live session does not automount internal disks (a Windows partition would be mounted
    read-write and blivet's ntfsresize probe would refuse). Removable media keep automounting."""

    def rules(self):
        return [line.strip() for line in read(SHARED, *RULE.split("/")).splitlines()
                if line.strip() and not line.strip().startswith("#")]

    def test_rule_file_ships_in_system_files_so_only_the_iso_gets_it(self):
        self.assertTrue(os.path.isfile(os.path.join(SHARED, *RULE.split("/"))))

    def test_disks_and_partitions_that_are_not_removable_get_no_automount(self):
        rules = self.rules()
        self.assertIn('SUBSYSTEM=="block", ENV{DEVTYPE}=="disk", ATTR{removable}=="0", ENV{UDISKS_AUTO}="0", ENV{UDISKS_IGNORE}="1"', rules)
        self.assertIn('SUBSYSTEM=="block", ENV{DEVTYPE}=="partition", ATTRS{removable}=="0", ENV{UDISKS_AUTO}="0", ENV{UDISKS_IGNORE}="1"', rules)

    def test_the_rule_never_sets_automount_on_for_anything(self):
        for line in self.rules():
            self.assertNotIn('UDISKS_AUTO}="1"', line)
            self.assertNotIn('UDISKS_IGNORE}="0"', line)

    def test_removable_media_are_not_matched(self):
        for line in self.rules():
            if "UDISKS_AUTO" in line:
                self.assertIn('removable}=="0"', line)

    def test_build_copies_system_files_into_the_live_image(self):
        self.assertIn("/src/system_files/shared/.", read(INSTALLER, "build.sh"))


class TestWindowsDrivesOff(unittest.TestCase):
    """The installer's live session does not mount the Windows drives read-write at boot. The base
    image's sparkos-windows-drives.service would mount the NTFS partition Anaconda is about to
    shrink, and Anaconda's ntfsresize probe refuses a mounted partition. Only the ISO gets this
    drop-in; the base unit is unchanged."""

    DROPIN = "usr/lib/systemd/system/sparkos-windows-drives.service.d/10-installer.conf"
    BASE_UNIT = os.path.join(INSTALLER, "..", "files", "system", "usr", "lib", "systemd", "system",
                             "sparkos-windows-drives.service")

    def lines(self):
        return [line.strip() for line in read(SHARED, *self.DROPIN.split("/")).splitlines()
                if line.strip() and not line.strip().startswith("#")]

    def test_drop_in_ships_in_system_files_so_only_the_iso_gets_it(self):
        self.assertTrue(os.path.isfile(os.path.join(SHARED, *self.DROPIN.split("/"))))

    def test_exec_start_is_reset_then_replaced_by_a_no_op(self):
        execs = [line for line in self.lines() if line.startswith("ExecStart=")]
        self.assertEqual(execs, ["ExecStart=", "ExecStart=/bin/true"])

    def test_the_base_unit_is_left_alone(self):
        self.assertTrue(os.path.isfile(self.BASE_UNIT))
        with open(self.BASE_UNIT, encoding="utf-8") as f:
            self.assertIn("ExecStart=/usr/libexec/sparkos-windows-drives", f.read())


class TestHooksAndKickstart(unittest.TestCase):
    def test_no_yad_or_firefox_in_hooks(self):
        installs = hook_install_lines()
        self.assertTrue(installs)
        for line in installs:
            self.assertNotRegex(line, r"\byad\b")
            self.assertNotRegex(line, r"\bfirefox\b")
            self.assertNotRegex(line, r"\bqrencode\b")
        hook = read(INSTALLER, "titanoboa_hook_postrootfs.sh")
        self.assertNotIn("%onerror", hook)
        self.assertNotIn("detect_bitlocker", hook)
        self.assertIn("anaconda-live", " ".join(installs))
        self.assertIn("anaconda-webui", hook)
        self.assertIn("gparted", hook)

    def test_firefox_and_yad_are_removed_and_checked(self):
        hook = read(INSTALLER, "titanoboa_hook_postrootfs.sh")
        self.assertIn("rpm -e --nodeps firefox", hook)
        self.assertIn("for pkg in firefox yad", hook)
        self.assertIn('rpm -q "$pkg"', hook)

    def test_kickstart_includes_post_look(self):
        hook = read(INSTALLER, "titanoboa_hook_postrootfs.sh")
        bootc = hook.index("install-configure-upgrade.ks\n")
        look = hook.index("%include /usr/share/spark-install/post-look.ks")
        self.assertGreater(look, bootc)
        self.assertTrue(os.path.isfile(os.path.join(SHARED, "usr", "share", "spark-install",
                                                    "post-look.ks")))

    def test_liveinst_desktop_and_autostart_are_gone(self):
        hook = read(INSTALLER, "titanoboa_hook_postrootfs.sh")
        self.assertNotIn("sparkos-liveinst.desktop", hook)
        self.assertNotIn("NoDisplay", hook)
        self.assertIn("getty@tty3.service", hook)
        self.assertFalse(os.path.exists(os.path.join(SHARED, "usr", "bin", "on_gui_login.sh")))
        self.assertFalse(os.path.exists(os.path.join(
            SHARED, "etc", "skel", ".config", "autostart", "on_gui_login.desktop")))

    def test_greetd_initial_session_is_spark_install(self):
        hook = read(INSTALLER, "titanoboa_hook_postrootfs.sh")
        self.assertIn('command = "/usr/bin/spark-install-session"', hook)
        self.assertNotIn("spark-wl-session", hook)

    def test_build_installs_the_launchers_and_excludes_spike(self):
        build = read(INSTALLER, "build.sh")
        self.assertIn("/usr/lib/spark-install", build)
        self.assertIn("/usr/bin/spark-install-session", build)
        self.assertIn("/usr/bin/spark-install", build)
        self.assertIn("/usr/libexec/spark-install-startup", build)
        self.assertIn("a11y.py", build)
        self.assertIn("--exclude=./spike", build)
        hook = read(INSTALLER, "titanoboa_hook_postrootfs.sh")
        self.assertIn("ln -sfn /usr/lib/spark-install/spark-install-backend "
                      "/usr/libexec/anaconda/webui-desktop", hook)

    def test_the_webui_desktop_swap_is_checked_before_it_is_made(self):
        hook = read(INSTALLER, "titanoboa_hook_postrootfs.sh")
        self.assertIn("test -f /usr/libexec/anaconda/webui-desktop", hook)
        self.assertIn("grep -q 'webui-desktop' /usr/bin/liveinst", hook)
        swap = hook.index("ln -sfn /usr/lib/spark-install/spark-install-backend")
        self.assertLess(hook.index("test -f /usr/libexec/anaconda/webui-desktop"), swap)
        self.assertLess(hook.index("grep -q 'webui-desktop' /usr/bin/liveinst"), swap)
        self.assertIn("exit 1", hook[hook.index("test -f /usr/libexec/anaconda/webui-desktop"):swap])


class TestSessionScripts(unittest.TestCase):
    def test_session_script_runs_compositor_with_startup(self):
        path = os.path.join(SPARK_INSTALL, "spark-install-session")
        self.assertTrue(os.access(path, os.X_OK))
        subprocess.run(["bash", "-n", path], check=True)
        tmp = scratch()
        try:
            bindir = os.path.join(tmp, "bin")
            os.makedirs(bindir)
            record = os.path.join(tmp, "args")
            stub(os.path.join(bindir, "spark-compositor"),
                 'printf "%s\\n" "$@" >"' + record + '"\n')
            home = os.path.join(tmp, "home")
            os.makedirs(home)
            env = {"PATH": bindir + ":/usr/bin:/bin", "HOME": home,
                   "XDG_STATE_HOME": os.path.join(tmp, "state")}
            subprocess.run(["bash", path], env=env, check=True, timeout=60)
            args = read(record).split()
            self.assertEqual(args, ["-s", "/usr/libexec/spark-install-startup"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_session_sets_the_wayland_environment(self):
        text = read(SPARK_INSTALL, "spark-install-session")
        self.assertIn("export XDG_SESSION_TYPE=wayland", text)
        self.assertIn("export XDG_CURRENT_DESKTOP=sparkwl", text)
        self.assertIn("export GNOME_DESKTOP_SESSION_ID=this-is-deprecated", text)

    def test_startup_restarts_five_times(self):
        path = os.path.join(SPARK_INSTALL, "spark-install-startup")
        self.assertTrue(os.access(path, os.X_OK))
        subprocess.run(["bash", "-n", path], check=True)
        tmp = scratch()
        try:
            record = os.path.join(tmp, "runs")
            fake = os.path.join(tmp, "spark-install")
            stub(fake, 'echo "run${*:+ $*}" >>"%s"\nexit 1\n' % record)
            env = {"PATH": "/usr/bin:/bin", "SPARK_INSTALL_BIN": fake,
                   "SPARK_INSTALL_RESTART_DELAY": "0"}
            proc = subprocess.run(["bash", path], env=env, timeout=60)
            self.assertNotEqual(proc.returncode, 0)
            runs = read(record).splitlines()
            self.assertEqual(runs, ["run"] * 5 + ["run --failed-only"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_startup_stops_when_the_window_exits_cleanly(self):
        path = os.path.join(SPARK_INSTALL, "spark-install-startup")
        tmp = scratch()
        try:
            record = os.path.join(tmp, "runs")
            fake = os.path.join(tmp, "spark-install")
            stub(fake, 'echo "run${*:+ $*}" >>"%s"\nexit 0\n' % record)
            env = {"PATH": "/usr/bin:/bin", "SPARK_INSTALL_BIN": fake,
                   "SPARK_INSTALL_RESTART_DELAY": "0"}
            proc = subprocess.run(["bash", path], env=env, timeout=60)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(read(record).splitlines(), ["run"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestSpikeScript(unittest.TestCase):
    def test_the_live_spike_no_longer_probes_firefox(self):
        spike = read(INSTALLER, "..", ".github", "scripts", "install-test", "spike-in-live.sh")
        self.assertNotIn("firefox", spike)


class TestDesktopAndPolkit(unittest.TestCase):
    def test_policy_is_well_formed_and_names_liveinst(self):
        path = os.path.join(SHARED, "usr", "share", "polkit-1", "actions",
                            "dev.wolklaw.spark.install.policy")
        root = ET.parse(path).getroot()
        exec_paths = [a.text for a in root.iter("annotate")
                      if a.get("key") == "org.freedesktop.policykit.exec.path"]
        self.assertEqual(exec_paths, ["/usr/libexec/spark-install-backend-start"])

    def test_the_wrapper_takes_no_arguments_and_starts_liveinst(self):
        wrapper = os.path.join(SPARK_INSTALL, "spark-install-backend-start")
        self.assertTrue(os.access(wrapper, os.X_OK))
        subprocess.run(["sh", "-n", wrapper], check=True)
        text = read(wrapper)
        self.assertIn("exec /usr/bin/liveinst\n", text)
        self.assertNotIn('"$@"', text)
        self.assertNotIn("$*", text)
        proc = subprocess.run(["sh", wrapper, "--kickstart=/tmp/x.ks"], capture_output=True,
                              timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(b"no arguments", proc.stderr)

    def test_session_has_the_same_video_and_java_env_as_the_spark_session(self):
        session = read(SPARK_INSTALL, "spark-install-session")
        self.assertIn("export SDL_VIDEODRIVER=wayland,x11", session)
        self.assertIn("export _JAVA_AWT_WM_NONREPARENTING=1", session)
        self.assertIn("SSH_AUTH_SOCK", session)

    def test_build_refuses_an_image_with_firefox_or_yad(self):
        build = read(INSTALLER, "build.sh")
        self.assertIn("for pkg in firefox yad", build)
        self.assertIn('rpm -q "$pkg"', build)

    def test_build_installs_the_wrapper_as_a_file_at_the_policy_path(self):
        build = read(INSTALLER, "build.sh")
        self.assertIn("install -m 0755 /usr/lib/spark-install/spark-install-backend-start "
                      "/usr/libexec/spark-install-backend-start", build)

    def test_desktop_entry_starts_spark_install(self):
        path = os.path.join(SHARED, "usr", "share", "applications", "spark-install.desktop")
        text = read(path)
        self.assertIn("Exec=/usr/bin/spark-install\n", text)
        self.assertIn("NoDisplay=false", text)
        self.assertNotIn("OnlyShowIn", text)


def tearDownModule():
    shutil.rmtree(SCRATCH_ROOT, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
