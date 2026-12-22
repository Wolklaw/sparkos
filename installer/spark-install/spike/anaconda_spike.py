#!/usr/bin/python3
"""Task 1 spike: exercise every Anaconda D-Bus call Spark Install needs on Fedora 45.

Runs as root in the live ISO after liveinst creates /run/anaconda/backend_ready and
/run/anaconda/bus.address. Connects to Anaconda's private bus via Gio.DBusConnection,
introspects every object (saving XML into fixtures/introspect_*.xml), runs every call
from Task 1 Step 2 in order, records args and replies to fixtures/<name>.json, and
writes PASS/FAIL per call to spike-result.json.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from gi.repository import Gio, GLib

BUS_BOSS = "org.fedoraproject.Anaconda.Boss"
PATH_BOSS = "/org/fedoraproject/Anaconda/Boss"

BUS_LOCALIZATION = "org.fedoraproject.Anaconda.Modules.Localization"
PATH_LOCALIZATION = "/org/fedoraproject/Anaconda/Modules/Localization"

BUS_TIMEZONE = "org.fedoraproject.Anaconda.Modules.Timezone"
PATH_TIMEZONE = "/org/fedoraproject/Anaconda/Modules/Timezone"

BUS_USERS = "org.fedoraproject.Anaconda.Modules.Users"
PATH_USERS = "/org/fedoraproject/Anaconda/Modules/Users"

BUS_STORAGE = "org.fedoraproject.Anaconda.Modules.Storage"
PATH_STORAGE = "/org/fedoraproject/Anaconda/Modules/Storage"
PATH_DISK_SELECTION = "/org/fedoraproject/Anaconda/Modules/Storage/DiskSelection"
PATH_DISK_INIT = "/org/fedoraproject/Anaconda/Modules/Storage/DiskInitialization"
PATH_GLOBAL_TREE = "/org/fedoraproject/Anaconda/Modules/Storage/DeviceTree"

IFACE_PROPS = "org.freedesktop.DBus.Properties"
IFACE_INTROSPECT = "org.freedesktop.DBus.Introspectable"
IFACE_TASK = "org.fedoraproject.Anaconda.Task"
IFACE_PART = "org.fedoraproject.Anaconda.Modules.Storage.Partitioning"
IFACE_PART_AUTO = "org.fedoraproject.Anaconda.Modules.Storage.Partitioning.Automatic"
IFACE_TREE_VIEWER = "org.fedoraproject.Anaconda.Modules.Storage.DeviceTree.Viewer"
IFACE_TREE_RESIZABLE = "org.fedoraproject.Anaconda.Modules.Storage.DeviceTree.Resizable"
IFACE_TREE_HANDLER = "org.fedoraproject.Anaconda.Modules.Storage.DeviceTree.Handler"

CLEAR_PARTITIONS_NONE = 0
# Automatic partitioning scheme numbers in Request["partitioning-scheme"] (anaconda-webui's
# configurationSchemeToDBus; pykickstart AUTOPART_TYPE_*)
SCHEME_IDS = {"PLAIN": 0, "BTRFS": 1, "LVM": 2, "LVM_THINP": 3, "STRATIS": 4}
TIMEZONE_PRIORITY_USER = 90
MIB = 1024 * 1024
GIB = 1024 * 1024 * 1024


def log(msg):
    print(f"[spike {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def sanitize_filename(name):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)


def to_jsonable(obj):
    """Convert GLib.Variant and nested Python values cleanly for JSON."""
    if isinstance(obj, GLib.Variant):
        return to_jsonable(obj.unpack())
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(x) for x in obj]
    if isinstance(obj, (bytes, bytearray)):
        try:
            return obj.decode("utf-8")
        except UnicodeDecodeError:
            return list(obj)
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    return str(obj)


def variant_unwrap_one(v):
    """Unpack a 1-element D-Bus reply tuple, or None for ()."""
    if v is None:
        return None
    n = v.n_children()
    if n == 0:
        return None
    if n == 1:
        return to_jsonable(v.get_child_value(0))
    return to_jsonable(v)


def hash_password(plaintext):
    res = subprocess.run(
        ["openssl", "passwd", "-6", "-stdin"],
        input=plaintext + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def parse_introspection(xml_text):
    """Parse D-Bus introspection XML into {iface: {methods, properties, signals}}."""
    root = ET.fromstring(xml_text)
    ifaces = {}
    for iface in root.findall("interface"):
        iname = iface.attrib["name"]
        methods = {}
        for m in iface.findall("method"):
            in_args = [a.attrib["type"] for a in m.findall("arg") if a.attrib.get("direction", "in") == "in"]
            out_args = [a.attrib["type"] for a in m.findall("arg") if a.attrib.get("direction") == "out"]
            methods[m.attrib["name"]] = ("".join(in_args), "".join(out_args))
        props = {}
        for p in iface.findall("property"):
            props[p.attrib["name"]] = (p.attrib["type"], p.attrib.get("access", ""))
        signals = {}
        for s in iface.findall("signal"):
            s_args = [a.attrib["type"] for a in s.findall("arg")]
            signals[s.attrib["name"]] = "".join(s_args)
        ifaces[iname] = {"methods": methods, "properties": props, "signals": signals}
    return ifaces


class Spike:
    def __init__(self, out_dir):
        self.out_dir = out_dir
        self.fixtures_dir = os.path.join(out_dir, "fixtures")
        os.makedirs(self.fixtures_dir, exist_ok=True)
        self.results = {}
        self.conn = None
        self.introspections = {}

    def flush_results(self):
        path = os.path.join(self.out_dir, "spike-result.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.results, f, indent=2, sort_keys=False)
            f.write("\n")
        os.replace(tmp, path)

    def record(self, name, args, reply, status, meta=None):
        self.results[name] = status
        payload = {
            "call": name,
            "status": status,
            "args": to_jsonable(args),
            "reply": to_jsonable(reply),
        }
        if meta:
            payload["meta"] = to_jsonable(meta)
        fpath = os.path.join(self.fixtures_dir, f"{sanitize_filename(name)}.json")
        with open(fpath, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.write("\n")
        self.flush_results()
        log(f"{name}: {status}")

    def note(self, name, args, reply, status, meta=None):
        """Write a fixture for a call that is not part of the PASS/FAIL gate (e.g. a method this
        Anaconda does not have, recorded so later tasks know)."""
        payload = {"call": name, "status": status, "args": to_jsonable(args), "reply": to_jsonable(reply)}
        if meta:
            payload["meta"] = to_jsonable(meta)
        fpath = os.path.join(self.fixtures_dir, f"{sanitize_filename(name)}.json")
        with open(fpath, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.write("\n")
        log(f"{name}: {status}")

    def introspect(self, bus_name, path, label):
        key = (bus_name, path)
        try:
            reply = self.conn.call_sync(
                bus_name,
                path,
                IFACE_INTROSPECT,
                "Introspect",
                None,
                GLib.VariantType("(s)"),
                Gio.DBusCallFlags.NONE,
                30_000,
                None,
            )
            xml_text = reply.get_child_value(0).get_string()
            xml_path = os.path.join(self.fixtures_dir, f"introspect_{sanitize_filename(label)}.xml")
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(xml_text)
            parsed = parse_introspection(xml_text)
            self.introspections[key] = parsed
            return parsed
        except Exception as e:  # noqa: BLE001
            log(f"introspect {label} ({bus_name} {path}) failed: {e}")
            self.introspections[key] = {}
            return {}

    def find_method(self, bus_name, path, preferred_iface, method_name):
        """Return (iface, in_sig, out_sig) for method_name on (bus_name, path), or None."""
        parsed = self.introspections.get((bus_name, path), {})
        if preferred_iface in parsed and method_name in parsed[preferred_iface]["methods"]:
            in_sig, out_sig = parsed[preferred_iface]["methods"][method_name]
            return preferred_iface, in_sig, out_sig
        for iname, info in parsed.items():
            if iname.startswith("org.fedoraproject.Anaconda.") and method_name in info["methods"]:
                in_sig, out_sig = info["methods"][method_name]
                return iname, in_sig, out_sig
        return None

    def find_property(self, bus_name, path, preferred_iface, prop_name):
        """Return (iface, prop_sig, access) for prop_name on (bus_name, path), or None."""
        parsed = self.introspections.get((bus_name, path), {})
        if preferred_iface in parsed and prop_name in parsed[preferred_iface]["properties"]:
            psig, access = parsed[preferred_iface]["properties"][prop_name]
            return preferred_iface, psig, access
        for iname, info in parsed.items():
            if iname.startswith("org.fedoraproject.Anaconda.") and prop_name in info["properties"]:
                psig, access = info["properties"][prop_name]
                return iname, psig, access
        return None

    def describe_object(self, bus_name, path):
        parsed = self.introspections.get((bus_name, path), {})
        summary = {}
        for iname, info in parsed.items():
            if iname.startswith("org.fedoraproject.Anaconda."):
                summary[iname] = {
                    "methods": sorted(info["methods"].keys()),
                    "properties": sorted(info["properties"].keys()),
                }
        return summary

    def call_raw(self, bus_name, path, iface, method, params=None, timeout_ms=120_000):
        return self.conn.call_sync(
            bus_name,
            path,
            iface,
            method,
            params,
            None,
            Gio.DBusCallFlags.NONE,
            timeout_ms,
            None,
        )

    def get_prop_raw(self, bus_name, path, iface, prop_name):
        reply = self.call_raw(
            bus_name,
            path,
            IFACE_PROPS,
            "Get",
            GLib.Variant("(ss)", (iface, prop_name)),
        )
        return reply.get_child_value(0).get_variant()

    def set_prop_raw(self, bus_name, path, iface, prop_name, value_variant):
        self.call_raw(
            bus_name,
            path,
            IFACE_PROPS,
            "Set",
            GLib.Variant("(ssv)", (iface, prop_name, value_variant)),
        )

    def call_checked(self, rec_name, bus_name, path, preferred_iface, method, params=None, args_log=None, timeout_ms=120_000):
        found = self.find_method(bus_name, path, preferred_iface, method)
        iface = found[0] if found else preferred_iface
        in_sig = found[1] if found else None
        out_sig = found[2] if found else None
        try:
            reply = self.call_raw(bus_name, path, iface, method, params, timeout_ms=timeout_ms)
            unpacked = variant_unwrap_one(reply)
            self.record(
                rec_name,
                args_log if args_log is not None else to_jsonable(params),
                unpacked,
                "PASS",
                meta={
                    "bus": bus_name,
                    "path": path,
                    "interface": iface,
                    "method": method,
                    "in_sig": in_sig,
                    "out_sig": out_sig,
                    "reply_type": reply.get_type_string() if reply else None,
                },
            )
            return True, unpacked
        except Exception as e:  # noqa: BLE001
            self.record(
                rec_name,
                args_log if args_log is not None else to_jsonable(params),
                None,
                f"FAIL: {e}",
                meta={
                    "bus": bus_name,
                    "path": path,
                    "interface": iface,
                    "method": method,
                    "available": self.describe_object(bus_name, path),
                },
            )
            return False, None

    def set_prop_checked(self, rec_name, bus_name, path, preferred_iface, prop_name, value_variant):
        found = self.find_property(bus_name, path, preferred_iface, prop_name)
        iface = found[0] if found else preferred_iface
        try:
            self.set_prop_raw(bus_name, path, iface, prop_name, value_variant)
            got = self.get_prop_raw(bus_name, path, iface, prop_name)
            unpacked = to_jsonable(got)
            self.record(
                rec_name,
                {"property": prop_name, "value": to_jsonable(value_variant)},
                unpacked,
                "PASS",
                meta={
                    "bus": bus_name,
                    "path": path,
                    "interface": iface,
                    "property": prop_name,
                    "variant_type": got.get_type_string(),
                },
            )
            return True, unpacked
        except Exception as e:  # noqa: BLE001
            self.record(
                rec_name,
                {"property": prop_name, "value": to_jsonable(value_variant)},
                None,
                f"FAIL: {e}",
                meta={
                    "bus": bus_name,
                    "path": path,
                    "interface": iface,
                    "property": prop_name,
                    "available": self.describe_object(bus_name, path),
                },
            )
            return False, None

    def run_task(self, bus_name, task_path, label, timeout_s=600, want_result=False):
        """Run an org.fedoraproject.Anaconda.Task: Start, wait for Stopped, Finish.

        GetResult is called only when want_result is set. Every Anaconda task has the method,
        but tasks that return nothing (ScanDevices, ConfigurePartitioning) raise
        org.fedoraproject.Anaconda.NoResultError from it. anaconda-webui reads the result of
        ValidateWithTask only, and so does this spike.
        """
        info = self.introspect(bus_name, task_path, f"task_{label}")
        task_iface = IFACE_TASK
        for iname in info:
            if iname == IFACE_TASK:
                task_iface = iname
                break

        events = {
            "progress": [],
            "succeeded": False,
            "failed": False,
            "stopped": False,
            "timed_out": False,
        }
        loop = GLib.MainLoop()

        def on_signal(_conn, _sender, _obj_path, _iface, signal_name, parameters):
            data = to_jsonable(parameters)
            if signal_name == "ProgressChanged":
                events["progress"].append(data)
                log(f"  task[{label}] ProgressChanged: {data}")
            elif signal_name == "Succeeded":
                events["succeeded"] = True
                log(f"  task[{label}] Succeeded")
            elif signal_name == "Failed":
                events["failed"] = True
                log(f"  task[{label}] Failed")
            elif signal_name == "Stopped":
                events["stopped"] = True
                log(f"  task[{label}] Stopped")
                if loop.is_running():
                    loop.quit()

        sub_id = self.conn.signal_subscribe(
            bus_name,
            task_iface,
            None,
            task_path,
            None,
            Gio.DBusSignalFlags.NONE,
            on_signal,
        )

        def on_timeout():
            events["timed_out"] = True
            log(f"  task[{label}] TIMEOUT after {timeout_s}s")
            if loop.is_running():
                loop.quit()
            return False

        timeout_id = GLib.timeout_add_seconds(timeout_s, on_timeout)
        finish_err = None
        result_val = None
        try:
            self.call_raw(bus_name, task_path, task_iface, "Start", None)
            # In case the task completed synchronously before loop.run()
            if not events["stopped"]:
                loop.run()
        finally:
            GLib.source_remove(timeout_id)
            self.conn.signal_unsubscribe(sub_id)

        try:
            self.call_raw(bus_name, task_path, task_iface, "Finish", None)
        except Exception as e:  # noqa: BLE001
            finish_err = str(e)

        if finish_err is None and want_result:
            try:
                r = self.call_raw(bus_name, task_path, task_iface, "GetResult", None)
                result_val = variant_unwrap_one(r)
            except Exception as e:  # noqa: BLE001
                finish_err = f"GetResult failed: {e}"

        return {
            "task_path": task_path,
            "events": events,
            "finish_error": finish_err,
            "result": result_val,
            "info": info,
        }

    def run(self, bus_address_file, target_disk):
        # 1. Connect to Anaconda's private bus
        try:
            with open(bus_address_file, encoding="utf-8") as f:
                address = f.read().strip()
            if not address:
                raise RuntimeError(f"{bus_address_file} is empty")
            self.conn = Gio.DBusConnection.new_for_address_sync(
                address,
                Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None,
                None,
            )
            self.record("bus_connect", {"address_file": bus_address_file}, {"address": address}, "PASS")
        except Exception as e:  # noqa: BLE001
            self.record("bus_connect", {"address_file": bus_address_file}, None, f"FAIL: {e}")
            return 1

        # 2. Boss: GetModules, SetLocale
        self.introspect(BUS_BOSS, PATH_BOSS, "boss")
        self.call_checked("boss_get_modules", BUS_BOSS, PATH_BOSS, BUS_BOSS, "GetModules")
        self.call_checked(
            "boss_set_locale",
            BUS_BOSS,
            PATH_BOSS,
            BUS_BOSS,
            "SetLocale",
            GLib.Variant("(s)", ("fr_FR.UTF-8",)),
            args_log=["fr_FR.UTF-8"],
        )

        # 3. Localization
        self.introspect(BUS_LOCALIZATION, PATH_LOCALIZATION, "localization")
        self.call_checked("localization_get_languages", BUS_LOCALIZATION, PATH_LOCALIZATION, BUS_LOCALIZATION, "GetLanguages")
        ok_loc, fr_locales = self.call_checked(
            "localization_get_locales",
            BUS_LOCALIZATION,
            PATH_LOCALIZATION,
            BUS_LOCALIZATION,
            "GetLocales",
            GLib.Variant("(s)", ("fr",)),
            args_log=["fr"],
        )
        sample_locale = "fr_FR.UTF-8"
        if ok_loc and isinstance(fr_locales, list) and fr_locales and sample_locale not in fr_locales:
            sample_locale = fr_locales[0]
        self.call_checked(
            "localization_get_locale_data",
            BUS_LOCALIZATION,
            PATH_LOCALIZATION,
            BUS_LOCALIZATION,
            "GetLocaleData",
            GLib.Variant("(s)", (sample_locale,)),
            args_log=[sample_locale],
        )
        self.call_checked(
            "localization_get_keyboard_layouts",
            BUS_LOCALIZATION,
            PATH_LOCALIZATION,
            BUS_LOCALIZATION,
            "GetKeyboardLayouts",
        )
        self.set_prop_checked(
            "localization_set_language",
            BUS_LOCALIZATION,
            PATH_LOCALIZATION,
            BUS_LOCALIZATION,
            "Language",
            GLib.Variant("s", "fr_FR.UTF-8"),
        )
        if self.find_property(BUS_LOCALIZATION, PATH_LOCALIZATION, BUS_LOCALIZATION, "XLayouts"):
            self.set_prop_checked(
                "localization_set_x_layouts",
                BUS_LOCALIZATION,
                PATH_LOCALIZATION,
                BUS_LOCALIZATION,
                "XLayouts",
                GLib.Variant("as", ["fr"]),
            )
        else:
            self.call_checked(
                "localization_set_x_layouts",
                BUS_LOCALIZATION,
                PATH_LOCALIZATION,
                BUS_LOCALIZATION,
                "SetXLayouts",
                GLib.Variant("(as)", (["fr"],)),
                args_log=[["fr"]],
            )
        comp_m = self.find_method(BUS_LOCALIZATION, PATH_LOCALIZATION, BUS_LOCALIZATION, "SetCompositorLayouts")
        if comp_m and comp_m[1] == "as":
            comp_params = GLib.Variant("(as)", (["fr"],))
            comp_args = [["fr"]]
        else:
            comp_params = GLib.Variant("(asas)", (["fr"], []))
            comp_args = [["fr"], []]
        self.call_checked(
            "localization_set_compositor_layouts",
            BUS_LOCALIZATION,
            PATH_LOCALIZATION,
            BUS_LOCALIZATION,
            "SetCompositorLayouts",
            comp_params,
            args_log=comp_args,
        )

        # 4. Timezone
        self.introspect(BUS_TIMEZONE, PATH_TIMEZONE, "timezone")
        self.call_checked(
            "timezone_get_all_valid_timezones",
            BUS_TIMEZONE,
            PATH_TIMEZONE,
            BUS_TIMEZONE,
            "GetAllValidTimezones",
        )
        tz_m = self.find_method(BUS_TIMEZONE, PATH_TIMEZONE, BUS_TIMEZONE, "SetTimezoneWithPriority")
        tz_sig = f"({tz_m[1]})" if tz_m else "(si)"
        self.call_checked(
            "timezone_set_timezone_with_priority",
            BUS_TIMEZONE,
            PATH_TIMEZONE,
            BUS_TIMEZONE,
            "SetTimezoneWithPriority",
            GLib.Variant(tz_sig, ("Europe/Paris", TIMEZONE_PRIORITY_USER)),
            args_log=["Europe/Paris", TIMEZONE_PRIORITY_USER],
        )
        self.set_prop_checked(
            "timezone_set_is_utc",
            BUS_TIMEZONE,
            PATH_TIMEZONE,
            BUS_TIMEZONE,
            "IsUTC",
            GLib.Variant("b", False),
        )

        # 5. Users
        self.introspect(BUS_USERS, PATH_USERS, "users")
        self.call_checked(
            "users_guess_username",
            BUS_USERS,
            PATH_USERS,
            BUS_USERS,
            "GuessUsernameFromFullName",
            GLib.Variant("(s)", ("Élodie Test",)),
            args_log=["Élodie Test"],
        )
        crypted_pw = hash_password("sparkos-install-test")
        user_entry = {
            "name": GLib.Variant("s", "sparktest"),
            "gecos": GLib.Variant("s", "Spark Test"),
            "groups": GLib.Variant("as", ["wheel"]),
            "password": GLib.Variant("s", crypted_pw),
            "is-crypted": GLib.Variant("b", True),
        }
        self.set_prop_checked(
            "users_set_users",
            BUS_USERS,
            PATH_USERS,
            BUS_USERS,
            "Users",
            GLib.Variant("aa{sv}", [user_entry]),
        )
        self.set_prop_checked(
            "users_set_root_locked",
            BUS_USERS,
            PATH_USERS,
            BUS_USERS,
            "IsRootAccountLocked",
            GLib.Variant("b", True),
        )
        ok_admin, has_admin = self.call_checked(
            "users_check_admin_user_exists",
            BUS_USERS,
            PATH_USERS,
            BUS_USERS,
            "CheckAdminUserExists",
        )
        if ok_admin and not has_admin:
            self.record(
                "users_check_admin_user_exists",
                [],
                has_admin,
                "FAIL: CheckAdminUserExists returned False after setting wheel user",
            )

        # 6. Storage
        self.introspect(BUS_STORAGE, PATH_STORAGE, "storage")
        self.introspect(BUS_STORAGE, PATH_DISK_SELECTION, "disk_selection")
        self.introspect(BUS_STORAGE, PATH_DISK_INIT, "disk_initialization")
        self.introspect(BUS_STORAGE, PATH_GLOBAL_TREE, "global_device_tree")

        # 6a. ScanDevicesWithTask
        ok_scan, scan_task = self.call_checked(
            "storage_scan_devices_with_task",
            BUS_STORAGE,
            PATH_STORAGE,
            BUS_STORAGE,
            "ScanDevicesWithTask",
        )
        if ok_scan and scan_task:
            res = self.run_task(BUS_STORAGE, scan_task, "scan_devices", timeout_s=300)
            ok = res["events"]["succeeded"] and not res["events"]["failed"] and res["finish_error"] is None and not res["events"]["timed_out"]
            status = "PASS" if ok else f"FAIL: finish_error={res['finish_error']} events={res['events']}"
            self.record("storage_scan_devices_task_run", {"task": scan_task}, res["events"], status)

        # 6b. DiskSelection
        ok_usable, usable = self.call_checked(
            "storage_get_usable_disks",
            BUS_STORAGE,
            PATH_DISK_SELECTION,
            f"{BUS_STORAGE}.DiskSelection",
            "GetUsableDisks",
        )
        if ok_usable and isinstance(usable, list) and target_disk not in usable:
            self.record(
                "storage_get_usable_disks",
                [],
                usable,
                f"FAIL: target disk {target_disk!r} not in usable disks {usable!r}",
            )
        self.set_prop_checked(
            "storage_set_selected_disks",
            BUS_STORAGE,
            PATH_DISK_SELECTION,
            f"{BUS_STORAGE}.DiskSelection",
            "SelectedDisks",
            GLib.Variant("as", [target_disk]),
        )

        # 6c. DiskInitialization
        init_prop = self.find_property(BUS_STORAGE, PATH_DISK_INIT, f"{BUS_STORAGE}.DiskInitialization", "InitializationMode")
        init_sig = init_prop[1] if init_prop else "i"
        self.set_prop_checked(
            "storage_set_initialization_mode",
            BUS_STORAGE,
            PATH_DISK_INIT,
            f"{BUS_STORAGE}.DiskInitialization",
            "InitializationMode",
            GLib.Variant(init_sig, CLEAR_PARTITIONS_NONE),
        )

        # 6d. CreatePartitioning("AUTOMATIC")
        ok_part, part_path = self.call_checked(
            "storage_create_partitioning",
            BUS_STORAGE,
            PATH_STORAGE,
            BUS_STORAGE,
            "CreatePartitioning",
            GLib.Variant("(s)", ("AUTOMATIC",)),
            args_log=["AUTOMATIC"],
        )
        if not ok_part or not part_path:
            log("Partitioning creation failed; cannot continue storage or install steps")
            return 1
        self.introspect(BUS_STORAGE, part_path, "partitioning")

        # 6e. Partitioning.GetDeviceTree
        ok_tree, tree_path = self.call_checked(
            "storage_partitioning_get_device_tree",
            BUS_STORAGE,
            part_path,
            IFACE_PART,
            "GetDeviceTree",
        )
        if not ok_tree or not tree_path:
            log("GetDeviceTree failed; cannot continue storage or install steps")
            return 1
        self.introspect(BUS_STORAGE, tree_path, "device_tree")

        # 6f. DeviceTree Viewer queries
        ok_devs, all_devs = self.call_checked(
            "storage_get_devices",
            BUS_STORAGE,
            tree_path,
            IFACE_TREE_VIEWER,
            "GetDevices",
        )
        all_devs = all_devs if (ok_devs and isinstance(all_devs, list)) else []
        disk_devs = [d for d in all_devs if d == target_disk or d.startswith(target_disk)]
        if not disk_devs:
            disk_devs = all_devs

        dev_data_map = {}
        fmt_data_map = {}
        dev_err = None
        fmt_err = None
        for d in disk_devs:
            try:
                r = self.call_raw(BUS_STORAGE, tree_path, IFACE_TREE_VIEWER, "GetDeviceData", GLib.Variant("(s)", (d,)))
                dev_data_map[d] = variant_unwrap_one(r)
            except Exception as e:  # noqa: BLE001
                dev_err = f"{d}: {e}"
            try:
                r = self.call_raw(BUS_STORAGE, tree_path, IFACE_TREE_VIEWER, "GetFormatData", GLib.Variant("(s)", (d,)))
                fmt_data_map[d] = variant_unwrap_one(r)
            except Exception as e:  # noqa: BLE001
                fmt_err = f"{d}: {e}"
        self.record(
            "storage_get_device_data",
            {"devices": disk_devs},
            dev_data_map,
            "PASS" if (dev_data_map and not dev_err) else f"FAIL: {dev_err or 'no devices'}",
            meta={"bus": BUS_STORAGE, "path": tree_path, "interface": IFACE_TREE_VIEWER, "method": "GetDeviceData"},
        )
        self.record(
            "storage_get_format_data",
            {"devices": disk_devs},
            fmt_data_map,
            "PASS" if (fmt_data_map and not fmt_err) else f"FAIL: {fmt_err or 'no devices'}",
            meta={"bus": BUS_STORAGE, "path": tree_path, "interface": IFACE_TREE_VIEWER, "method": "GetFormatData"},
        )

        self.call_checked(
            "storage_get_disk_free_space",
            BUS_STORAGE,
            tree_path,
            IFACE_TREE_VIEWER,
            "GetDiskFreeSpace",
            GLib.Variant("(as)", ([target_disk],)),
            args_log=[[target_disk]],
        )

        req_m = self.find_method(BUS_STORAGE, tree_path, IFACE_TREE_VIEWER, "GetRequiredDeviceSize")
        if req_m and req_m[1]:
            req_params = GLib.Variant(f"({req_m[1]})", (10 * GIB,))
            req_args = [10 * GIB]
        else:
            req_params = None
            req_args = []
        self.call_checked(
            "storage_get_required_device_size",
            BUS_STORAGE,
            tree_path,
            IFACE_TREE_VIEWER,
            "GetRequiredDeviceSize",
            req_params,
            args_log=req_args,
        )

        self.call_checked(
            "storage_get_existing_systems",
            BUS_STORAGE,
            tree_path,
            IFACE_TREE_VIEWER,
            "GetExistingSystems",
        )

        # Locate the NTFS partition and the partition labelled SPIKESCRATCH
        ntfs_part = None
        scratch_part = None
        for d in disk_devs:
            if d == target_disk:
                continue
            fmt = fmt_data_map.get(d) or {}
            ftype = str(fmt.get("type", "")).lower()
            attrs = fmt.get("attrs") or {}
            label = str(attrs.get("label", ""))
            if ftype == "ntfs" and ntfs_part is None:
                ntfs_part = d
            if label == "SPIKESCRATCH" and scratch_part is None:
                scratch_part = d
        if ntfs_part is None:
            for cand in (f"{target_disk}p3", f"{target_disk}3"):
                if cand in dev_data_map:
                    ntfs_part = cand
                    break
        # The scratch partition is found by its file system label only (disks.sh prepare ... spike
        # makes it): guessing a partition number could delete the wrong partition.
        log(f"Identified partitions: ntfs={ntfs_part!r}, scratch={scratch_part!r}")

        # 6g. Resizable: IsDeviceShrinkable, ShrinkDevice, RemoveDevice
        if ntfs_part:
            ok_shr, shrinkable = self.call_checked(
                "storage_is_device_shrinkable",
                BUS_STORAGE,
                tree_path,
                IFACE_TREE_RESIZABLE,
                "IsDeviceShrinkable",
                GLib.Variant("(s)", (ntfs_part,)),
                args_log=[ntfs_part],
            )
            if ok_shr and not shrinkable:
                self.record(
                    "storage_is_device_shrinkable",
                    [ntfs_part],
                    shrinkable,
                    f"FAIL: IsDeviceShrinkable({ntfs_part!r}) returned False",
                )
            ntfs_size = int((dev_data_map.get(ntfs_part) or {}).get("size") or 0)
            fmt_ntfs = fmt_data_map.get(ntfs_part) or {}
            min_size = int(fmt_ntfs.get("min-size") or (dev_data_map.get(ntfs_part) or {}).get("min-size") or (1 * GIB))
            half_size = (ntfs_size // 2 // MIB) * MIB
            floor_size = ((min_size + 256 * MIB) // MIB + 1) * MIB
            target_size = max(half_size, floor_size)
            if ntfs_size and target_size >= ntfs_size:
                target_size = ((ntfs_size - 256 * MIB) // MIB) * MIB
            shrink_m = self.find_method(BUS_STORAGE, tree_path, IFACE_TREE_RESIZABLE, "ShrinkDevice")
            shrink_sig = f"({shrink_m[1]})" if shrink_m else "(st)"
            self.call_checked(
                "storage_shrink_device",
                BUS_STORAGE,
                tree_path,
                IFACE_TREE_RESIZABLE,
                "ShrinkDevice",
                GLib.Variant(shrink_sig, (ntfs_part, target_size)),
                args_log=[ntfs_part, target_size],
            )
        else:
            self.record("storage_is_device_shrinkable", [], None, "FAIL: no NTFS partition found on target disk")
            self.record("storage_shrink_device", [], None, "FAIL: no NTFS partition found on target disk")

        if scratch_part:
            self.call_checked(
                "storage_remove_device",
                BUS_STORAGE,
                tree_path,
                IFACE_TREE_RESIZABLE,
                "RemoveDevice",
                GLib.Variant("(s)", (scratch_part,)),
                args_log=[scratch_part],
            )
        else:
            self.record("storage_remove_device", [], None, "FAIL: no SPIKESCRATCH partition found on target disk")

        # 6h. Default partitioning scheme + Automatic Request
        # The plan names Storage.GetDefaultPartitioningScheme, which upstream anaconda-webui (main)
        # calls. Record whether this Anaconda has it. Where it is absent, the default scheme is the
        # value Anaconda puts in a new AUTOMATIC partitioning's Request["partitioning-scheme"]
        # (from the profile's [Storage] default_scheme; sparkos.conf says BTRFS), which is where
        # anaconda-webui 90, the version Fedora 45 ships, takes it from.
        default_scheme = None
        if self.find_method(BUS_STORAGE, PATH_STORAGE, BUS_STORAGE, "GetDefaultPartitioningScheme"):
            ok_scheme, default_scheme = self.call_checked(
                "storage_get_default_partitioning_scheme",
                BUS_STORAGE,
                PATH_STORAGE,
                BUS_STORAGE,
                "GetDefaultPartitioningScheme",
            )
        else:
            self.note(
                "storage_get_default_partitioning_scheme",
                [],
                None,
                "ABSENT: Storage has no GetDefaultPartitioningScheme in this Anaconda; "
                "see storage_default_partitioning_scheme",
                meta={"available": self.describe_object(BUS_STORAGE, PATH_STORAGE)},
            )

        # Read Automatic.Request preserving exact GVariant types per key
        req_map = {}
        try:
            req_var = self.get_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request")
            for i in range(req_var.n_children()):
                entry = req_var.get_child_value(i)
                k = entry.get_child_value(0).get_string()
                v = entry.get_child_value(1).get_variant()
                req_map[k] = v
            req_scheme = req_map["partitioning-scheme"].unpack() if "partitioning-scheme" in req_map else None
            if default_scheme is not None:
                # The method returns a scheme id string ("BTRFS"); the Request holds its number
                want = SCHEME_IDS.get(str(default_scheme))
                ok_def = want is not None and req_scheme == want
                why = f"GetDefaultPartitioningScheme={default_scheme!r}, Request partitioning-scheme={req_scheme!r}"
            else:
                ok_def = req_scheme == SCHEME_IDS["BTRFS"]
                why = f"Request partitioning-scheme={req_scheme!r}, expected {SCHEME_IDS['BTRFS']} (BTRFS, sparkos.conf default_scheme)"
            self.record(
                "storage_default_partitioning_scheme",
                {"source": "GetDefaultPartitioningScheme" if default_scheme is not None else "Automatic.Request default"},
                {"partitioning-scheme": req_scheme, "default_scheme": default_scheme},
                "PASS" if ok_def else f"FAIL: {why}",
                meta={"bus": BUS_STORAGE, "path": part_path, "interface": IFACE_PART_AUTO, "property": "Request",
                      "scheme_ids": SCHEME_IDS},
            )
            if req_scheme is not None:
                req_map["partitioning-scheme"] = GLib.Variant(req_map["partitioning-scheme"].get_type_string(), req_scheme)
            self.set_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request", GLib.Variant("a{sv}", req_map))
            got_req = self.get_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request")
            self.record(
                "storage_automatic_request",
                {"partitioning-scheme": req_scheme, "keys": sorted(req_map.keys())},
                to_jsonable(got_req),
                "PASS",
                meta={"bus": BUS_STORAGE, "path": part_path, "interface": IFACE_PART_AUTO, "property": "Request"},
            )
        except Exception as e:  # noqa: BLE001
            self.record(
                "storage_automatic_request",
                {"default_scheme": default_scheme},
                None,
                f"FAIL: {e}",
                meta={"available": self.describe_object(BUS_STORAGE, part_path)},
            )

        # 6i. Encryption test: SetEncrypt / SetPassphrase (or Request.encrypted / Request.passphrase),
        # verify readback, then restore to unencrypted before ConfigureWithTask so vm.py boot
        # boots unattended without stopping at a LUKS passphrase prompt.
        set_enc_m = self.find_method(BUS_STORAGE, part_path, IFACE_PART_AUTO, "SetEncrypt")
        if set_enc_m:
            self.call_checked(
                "storage_set_encrypt",
                BUS_STORAGE,
                part_path,
                set_enc_m[0],
                "SetEncrypt",
                GLib.Variant("(b)", (True,)),
                args_log=[True],
            )
        elif "encrypted" in req_map:
            try:
                enc_type = req_map["encrypted"].get_type_string()
                req_map["encrypted"] = GLib.Variant(enc_type, True)
                self.set_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request", GLib.Variant("a{sv}", req_map))
                got_req = to_jsonable(self.get_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request"))
                ok_e = got_req.get("encrypted") is True
                self.record(
                    "storage_set_encrypt",
                    {"encrypted": True},
                    {"encrypted": got_req.get("encrypted")},
                    "PASS" if ok_e else "FAIL: Request.encrypted did not read back True",
                    meta={"mechanism": "property Request.encrypted", "interface": IFACE_PART_AUTO},
                )
            except Exception as e:  # noqa: BLE001
                self.record("storage_set_encrypt", {"encrypted": True}, None, f"FAIL: {e}")
        else:
            self.record(
                "storage_set_encrypt",
                [True],
                None,
                "FAIL: neither SetEncrypt method nor Request.encrypted found",
                meta={"available": self.describe_object(BUS_STORAGE, part_path)},
            )

        set_pw_m = self.find_method(BUS_STORAGE, part_path, IFACE_PART_AUTO, "SetPassphrase")
        if set_pw_m:
            self.call_checked(
                "storage_set_passphrase",
                BUS_STORAGE,
                part_path,
                set_pw_m[0],
                "SetPassphrase",
                GLib.Variant("(s)", ("spike-test-passphrase",)),
                args_log=["<redacted>"],
            )
        elif "passphrase" in req_map:
            try:
                pw_type = req_map["passphrase"].get_type_string()
                req_map["passphrase"] = GLib.Variant(pw_type, "spike-test-passphrase")
                self.set_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request", GLib.Variant("a{sv}", req_map))
                got_req = to_jsonable(self.get_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request"))
                ok_p = bool(got_req.get("passphrase"))
                self.record(
                    "storage_set_passphrase",
                    {"passphrase": "<redacted>"},
                    {"passphrase_set": ok_p},
                    "PASS" if ok_p else "FAIL: Request.passphrase did not read back non-empty",
                    meta={"mechanism": "property Request.passphrase", "interface": IFACE_PART_AUTO},
                )
            except Exception as e:  # noqa: BLE001
                self.record("storage_set_passphrase", {"passphrase": "<redacted>"}, None, f"FAIL: {e}")
        else:
            self.record(
                "storage_set_passphrase",
                ["<redacted>"],
                None,
                "FAIL: neither SetPassphrase method nor Request.passphrase found",
                meta={"available": self.describe_object(BUS_STORAGE, part_path)},
            )

        # Turn encryption back off before ConfigureWithTask so the installed VM boots unattended
        try:
            if set_enc_m:
                self.call_raw(BUS_STORAGE, part_path, set_enc_m[0], "SetEncrypt", GLib.Variant("(b)", (False,)))
            elif "encrypted" in req_map:
                req_map["encrypted"] = GLib.Variant(req_map["encrypted"].get_type_string(), False)
            if set_pw_m:
                self.call_raw(BUS_STORAGE, part_path, set_pw_m[0], "SetPassphrase", GLib.Variant("(s)", ("",)))
            elif "passphrase" in req_map:
                req_map["passphrase"] = GLib.Variant(req_map["passphrase"].get_type_string(), "")
            if req_map and (not set_enc_m or not set_pw_m):
                self.set_prop_raw(BUS_STORAGE, part_path, IFACE_PART_AUTO, "Request", GLib.Variant("a{sv}", req_map))
            log("Reset encryption to False before ConfigureWithTask for unattended vm.py boot")
        except Exception as e:  # noqa: BLE001
            log(f"Warning: failed to reset encryption before ConfigureWithTask: {e}")

        # 6j. ConfigureWithTask -> ApplyPartitioning -> ValidateWithTask
        storage_ready = False
        ok_cfg, cfg_task = self.call_checked(
            "storage_configure_with_task",
            BUS_STORAGE,
            part_path,
            IFACE_PART,
            "ConfigureWithTask",
        )
        cfg_ok = False
        if ok_cfg and cfg_task:
            res = self.run_task(BUS_STORAGE, cfg_task, "configure_partitioning", timeout_s=300)
            cfg_ok = res["events"]["succeeded"] and not res["events"]["failed"] and res["finish_error"] is None and not res["events"]["timed_out"]
            status = "PASS" if cfg_ok else f"FAIL: finish_error={res['finish_error']} events={res['events']}"
            self.record("storage_configure_task_run", {"task": cfg_task}, res["events"], status)

        apply_m = self.find_method(BUS_STORAGE, PATH_STORAGE, BUS_STORAGE, "ApplyPartitioning")
        apply_sig = f"({apply_m[1]})" if apply_m else "(o)"
        ok_apply, _ = self.call_checked(
            "storage_apply_partitioning",
            BUS_STORAGE,
            PATH_STORAGE,
            BUS_STORAGE,
            "ApplyPartitioning",
            GLib.Variant(apply_sig, (part_path,)),
            args_log=[part_path],
        )

        val_path = part_path
        val_iface = IFACE_PART
        if not self.find_method(BUS_STORAGE, part_path, IFACE_PART, "ValidateWithTask"):
            if self.find_method(BUS_STORAGE, PATH_STORAGE, BUS_STORAGE, "ValidateWithTask"):
                val_path = PATH_STORAGE
                val_iface = BUS_STORAGE
        ok_val, val_task = self.call_checked(
            "storage_validate_with_task",
            BUS_STORAGE,
            val_path,
            val_iface,
            "ValidateWithTask",
        )
        if ok_val and val_task:
            res = self.run_task(BUS_STORAGE, val_task, "validate_partitioning", timeout_s=300, want_result=True)
            report = res["result"] or {}
            errs = report.get("error-messages", []) if isinstance(report, dict) else []
            val_ok = (
                res["events"]["succeeded"]
                and not res["events"]["failed"]
                and res["finish_error"] is None
                and not res["events"]["timed_out"]
                and not errs
            )
            status = "PASS" if val_ok else f"FAIL: errors={errs!r} finish_error={res['finish_error']} events={res['events']}"
            self.record("storage_validate_task_run", {"task": val_task}, {"events": res["events"], "report": report}, status)
            storage_ready = cfg_ok and ok_apply and val_ok

        # 6k. DeviceTree GetActions on the partitioning's device tree (where the shrink and the
        # delete were scheduled, and what ApplyPartitioning made the storage to install). It must
        # list a resize of the NTFS partition and a destroy of the scratch partition, matched on
        # the action fields, not on text (the new partitions can reuse the scratch one's name).
        ok_act, actions = self.call_checked(
            "storage_get_actions",
            BUS_STORAGE,
            tree_path,
            IFACE_TREE_VIEWER,
            "GetActions",
        )
        if ok_act:
            actions = actions if isinstance(actions, list) else []

            def has_action(kinds, device):
                return any(
                    isinstance(a, dict)
                    and a.get("action-type") in kinds
                    and a.get("object-type") == "device"
                    and device is not None
                    and a.get("device-name") == device
                    for a in actions
                )

            has_shrink = has_action(("resize",), ntfs_part)
            has_remove = has_action(("destroy", "remove", "delete"), scratch_part)
            if not (has_shrink and has_remove):
                self.record(
                    "storage_get_actions",
                    [],
                    actions,
                    f"FAIL: expected a device resize of {ntfs_part} ({has_shrink}) and a device destroy "
                    f"of {scratch_part} ({has_remove}) among {len(actions)} actions",
                    meta={"bus": BUS_STORAGE, "path": tree_path, "interface": IFACE_TREE_VIEWER, "method": "GetActions"},
                )

        # 7. Look hand-off: write /run/spark-install/appearance.json before InstallWithTasks
        try:
            os.makedirs("/run/spark-install", mode=0o755, exist_ok=True)
            appearance = {"theme": "light", "glitch": False}
            with open("/run/spark-install/appearance.json", "w", encoding="utf-8") as f:
                json.dump(appearance, f)
                f.write("\n")
            os.chmod("/run/spark-install/appearance.json", 0o644)
            self.record("look_write_appearance", {"path": "/run/spark-install/appearance.json"}, appearance, "PASS")
        except Exception as e:  # noqa: BLE001
            self.record("look_write_appearance", {"path": "/run/spark-install/appearance.json"}, None, f"FAIL: {e}")

        # 8. Boss properties + InstallWithTasks
        status_before = None
        if self.find_property(BUS_BOSS, PATH_BOSS, BUS_BOSS, "InstallationStatus"):
            try:
                status_before = to_jsonable(self.get_prop_raw(BUS_BOSS, PATH_BOSS, BUS_BOSS, "InstallationStatus"))
                self.record("boss_installation_status", {"when": "before_install"}, status_before, "PASS")
            except Exception as e:  # noqa: BLE001
                self.record("boss_installation_status", {"when": "before_install"}, None, f"FAIL: {e}")
        else:
            self.record(
                "boss_installation_status",
                {},
                None,
                "FAIL: InstallationStatus property not found on Boss",
                meta={"available": self.describe_object(BUS_BOSS, PATH_BOSS)},
            )

        if not storage_ready:
            log("Storage configuration/validation failed; skipping Boss.InstallWithTasks")
            self.record("boss_install_with_tasks", [], None, "FAIL: skipped because storage setup failed")
            return 1

        ok_inst, install_tasks = self.call_checked(
            "boss_install_with_tasks",
            BUS_BOSS,
            PATH_BOSS,
            BUS_BOSS,
            "InstallWithTasks",
        )
        if not ok_inst or not isinstance(install_tasks, list) or not install_tasks:
            self.record("boss_install_with_tasks", [], install_tasks, "FAIL: InstallWithTasks returned no tasks")
            return 1

        all_progress = []
        all_succeeded = True
        all_stopped = True
        finish_errors = []
        steps_recorded = []
        pending_err_prop_checked = False

        for idx, tpath in enumerate(install_tasks):
            tinfo = self.introspect(BUS_BOSS, tpath, f"install_task_{idx}")

            # GetSteps method or Steps property
            if self.find_method(BUS_BOSS, tpath, IFACE_TASK, "GetSteps"):
                ok_st, st_val = self.call_checked(
                    f"task_get_steps_{idx}",
                    BUS_BOSS,
                    tpath,
                    IFACE_TASK,
                    "GetSteps",
                )
                if ok_st:
                    steps_recorded.append({"task": tpath, "via": "method GetSteps", "steps": st_val})
            elif self.find_property(BUS_BOSS, tpath, IFACE_TASK, "Steps"):
                try:
                    st_val = to_jsonable(self.get_prop_raw(BUS_BOSS, tpath, IFACE_TASK, "Steps"))
                    steps_recorded.append({"task": tpath, "via": "property Steps", "steps": st_val})
                except Exception as e:  # noqa: BLE001
                    steps_recorded.append({"task": tpath, "error": str(e)})
            else:
                steps_recorded.append({"task": tpath, "error": "neither GetSteps method nor Steps property found"})

            # Check PendingErrorMessage on Boss or on Task
            if not pending_err_prop_checked:
                for p_path, p_iface in ((PATH_BOSS, BUS_BOSS), (tpath, IFACE_TASK)):
                    found_pe = self.find_property(BUS_BOSS, p_path, p_iface, "PendingErrorMessage")
                    if found_pe:
                        try:
                            pe_val = to_jsonable(self.get_prop_raw(BUS_BOSS, p_path, found_pe[0], "PendingErrorMessage"))
                            self.record(
                                "boss_pending_error_message",
                                {"path": p_path, "interface": found_pe[0]},
                                pe_val,
                                "PASS",
                            )
                        except Exception as e:  # noqa: BLE001
                            self.record("boss_pending_error_message", {"path": p_path}, None, f"FAIL: {e}")
                        pending_err_prop_checked = True
                        break

            res = self.run_task(BUS_BOSS, tpath, f"install_{idx}", timeout_s=5400)
            all_progress.append({"task": tpath, "progress": res["events"]["progress"]})
            if not res["events"]["succeeded"] or res["events"]["failed"] or res["events"]["timed_out"]:
                all_succeeded = False
            if not res["events"]["stopped"]:
                all_stopped = False
            if res["finish_error"] is not None:
                finish_errors.append({"task": tpath, "error": res["finish_error"]})
            if not all_succeeded or finish_errors:
                break

        if not pending_err_prop_checked:
            self.record(
                "boss_pending_error_message",
                {},
                None,
                "FAIL: PendingErrorMessage property not found on Boss or install Task",
                meta={
                    "boss_available": self.describe_object(BUS_BOSS, PATH_BOSS),
                    "task_available": self.describe_object(BUS_BOSS, install_tasks[0]),
                },
            )

        steps_ok = bool(steps_recorded) and all("error" not in s for s in steps_recorded)
        self.record(
            "task_get_steps",
            {"tasks": install_tasks},
            steps_recorded,
            "PASS" if steps_ok else f"FAIL: {steps_recorded}",
        )
        total_progress_events = sum(len(x["progress"]) for x in all_progress)
        self.record(
            "task_signals_progress_changed",
            {"tasks": install_tasks},
            all_progress,
            "PASS" if total_progress_events > 0 else "FAIL: no ProgressChanged signals received",
        )
        self.record(
            "task_signal_succeeded",
            {"tasks": install_tasks},
            {"all_succeeded": all_succeeded},
            "PASS" if all_succeeded else "FAIL: install task did not emit Succeeded (or Failed/timed out)",
        )
        self.record(
            "task_signal_stopped",
            {"tasks": install_tasks},
            {"all_stopped": all_stopped},
            "PASS" if all_stopped else "FAIL: install task did not emit Stopped",
        )
        self.record(
            "task_finish",
            {"tasks": install_tasks},
            {"errors": finish_errors},
            "PASS" if not finish_errors else f"FAIL: {finish_errors}",
        )

        # Re-read InstallationStatus after install
        if self.find_property(BUS_BOSS, PATH_BOSS, BUS_BOSS, "InstallationStatus"):
            try:
                status_after = to_jsonable(self.get_prop_raw(BUS_BOSS, PATH_BOSS, BUS_BOSS, "InstallationStatus"))
                self.record(
                    "boss_installation_status",
                    {"when": "before_and_after_install"},
                    {"before": status_before, "after": status_after},
                    "PASS",
                )
            except Exception as e:  # noqa: BLE001
                self.record("boss_installation_status", {"when": "after_install"}, None, f"FAIL: {e}")

        failed = [k for k, v in self.results.items() if not str(v).startswith("PASS")]
        log(f"Finished spike: {len(self.results) - len(failed)} PASS, {len(failed)} FAIL ({failed})")
        return 0 if not failed else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", required=True, help="Target disk kernel name (e.g. nvme0n1)")
    ap.add_argument("--out", required=True, help="Output directory for spike-result.json and fixtures/")
    ap.add_argument("--bus-address", default="/run/anaconda/bus.address")
    args = ap.parse_args()
    spike = Spike(args.out)
    sys.exit(spike.run(args.bus_address, args.disk))


if __name__ == "__main__":
    main()
