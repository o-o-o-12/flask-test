"""Supplemental scan contracts: real Flask routes with synthetic OS responses."""

import json
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from vm_checks.test_repair_contract import APP_ROOTS, windows_scan


class ScanResultsContract(unittest.TestCase):
    def query(self, module, client, endpoint, payloads):
        """Keep command construction real; replace only the native process leaf."""
        def run(command, **kwargs):
            self.assertEqual(kwargs.get("timeout"), 5)
            self.assertNotIn("shell", kwargs)
            command_text = " ".join(command)
            for name, payload in payloads.items():
                if name in command_text:
                    if isinstance(payload, Exception):
                        raise payload
                    return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")
            raise AssertionError("Unexpected native command: " + command_text)
        with patch.object(module.subprocess, "run", side_effect=run) as native:
            response = client.get(endpoint)
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(native.call_count, 3)
        return response.get_data(as_text=True)

    def test_updates_return_actual_description_and_date(self):
        payload = {"Description": "Fixture security update", "InstalledOn": "2026-11-24"}
        for root in APP_ROOTS:
            with self.subTest(application=str(root)), windows_scan(root) as (module, client):
                body = self.query(module, client, "/update", {"Get-HotFix": payload})
                self.assertEqual(body, "Most recent installed update: Fixture security update\nInstalled on: 2026-11-24")

    def test_updates_missing_or_malformed_data_remain_not_checked(self):
        payloads = [None, [], "unknown", {},
                    {"Description": "Security", "InstalledOn": ""},
                    {"Description": 42, "InstalledOn": "2026-11-24"},
                    {"Description": "Security", "InstalledOn": None},
                    FileNotFoundError("synthetic command unavailable")]
        for root in APP_ROOTS:
            for payload in payloads:
                with self.subTest(application=str(root), payload=repr(payload)), windows_scan(root) as (module, client):
                    body = self.query(module, client, "/update", {"Get-HotFix": payload})
                    self.assertIn("Not checked", body)
                    self.assertNotIn("Most recent installed update:", body)

    def test_defender_reports_boolean_status_and_actual_definition_age(self):
        for root in APP_ROOTS:
            for enabled, realtime, age in ((True, False, 0), (False, True, 14)):
                with self.subTest(application=str(root), enabled=enabled), windows_scan(root) as (module, client):
                    body = self.query(module, client, "/firewallantivirus", {
                        "Get-NetFirewallProfile": None,
                        "Get-CimInstance": {"displayName": "Fixture third-party antivirus", "productState": 0},
                        "Get-MpComputerStatus": {"AntivirusEnabled": enabled,
                                                 "RealTimeProtectionEnabled": realtime,
                                                 "AntivirusSignatureAge": age},
                    })
                    self.assertIn("Microsoft Defender antivirus: " + ("Enabled." if enabled else "Disabled."), body)
                    self.assertIn("Microsoft Defender real-time protection: " + ("Enabled." if realtime else "Disabled."), body)
                    self.assertIn(f"definitions age: {age} day(s)", body)
                    self.assertIn("Fixture third-party antivirus", body)
                    self.assertIn("Registration alone does not verify protection", body)
                    self.assertNotIn("Up to Date", body)
                    self.assertNotIn("Out of Date", body)

    def test_defender_untyped_status_and_unusable_age_are_not_checked(self):
        for root in APP_ROOTS:
            for value, age in (("true", "0"), (1, True), (0, -1), (None, 65535), ([], None)):
                with self.subTest(application=str(root), value=repr(value)), windows_scan(root) as (module, client):
                    body = self.query(module, client, "/firewallantivirus", {
                        "Get-NetFirewallProfile": None,
                        "Get-CimInstance": [None, {}, {"displayName": " "}, {"displayName": 3}],
                        "Get-MpComputerStatus": {"AntivirusEnabled": value,
                                                 "RealTimeProtectionEnabled": value,
                                                 "AntivirusSignatureAge": age},
                    })
                    self.assertIn("Microsoft Defender antivirus: Not checked.", body)
                    self.assertIn("Microsoft Defender real-time protection: Not checked.", body)
                    self.assertIn("Microsoft Defender definitions: Not checked.", body)
                    self.assertNotIn("Registered antivirus products:", body)

    def test_firewall_distinguishes_enabled_disabled_and_mixed_profiles(self):
        for root in APP_ROOTS:
            for enabled, expected in (([1, 1, 1], "Met."), ([0, 0, 0], "Not met."), ([True, False, True], "Partially met.")):
                with self.subTest(application=str(root), enabled=enabled), windows_scan(root) as (module, client):
                    profiles = [dict(Name=name, Enabled=value) for name, value in zip(("Domain", "Private", "Public"), enabled)]
                    body = self.query(module, client, "/firewallantivirus", {
                        "Get-NetFirewallProfile": profiles, "Get-CimInstance": None, "Get-MpComputerStatus": None,
                    })
                    self.assertTrue(body.startswith(expected), body)
                    self.assertIn("Antivirus protection and definitions: Not checked", body)
                    if expected == "Partially met.":
                        self.assertIn("profile(s): Private", body)

    def test_firewall_malformed_or_incomplete_profiles_are_not_checked(self):
        valid = [{"Name": name, "Enabled": 1} for name in ("Domain", "Private", "Public")]
        payloads = [None, [], "unknown", [None], [{"Name": "Unknown", "Enabled": 1}],
                    valid[:2], valid + [valid[0]],
                    [dict(valid[0], Enabled="true")] + valid[1:],
                    [dict(valid[0], Enabled=2)] + valid[1:],
                    [dict(valid[0], Enabled=1.0)] + valid[1:]]
        for root in APP_ROOTS:
            for payload in payloads:
                with self.subTest(application=str(root), payload=repr(payload)), windows_scan(root) as (module, client):
                    body = self.query(module, client, "/firewallantivirus", {
                        "Get-NetFirewallProfile": payload, "Get-CimInstance": None, "Get-MpComputerStatus": None,
                    })
                    self.assertTrue(body.startswith("Windows Firewall: Not checked."), body)

    def test_linux_endpoints_never_call_windows_facilities(self):
        for root in APP_ROOTS:
            with self.subTest(application=str(root)), windows_scan(root) as (module, client):
                with patch("platform.system", return_value="Linux"), patch.object(module.subprocess, "run") as process, \
                     patch.object(sys.modules["winreg"], "OpenKey") as registry, \
                     patch.object(module.ctypes, "windll", SimpleNamespace(), create=True):
                    for endpoint in ("/firewallantivirus", "/update", "/access"):
                        response = client.get(endpoint)
                        self.assertEqual(response.status_code, 200)
                        body = response.get_data(as_text=True)
                        self.assertIn("Not checked", body)
                        self.assertIn("require Windows", body)
                        self.assertIn("continue to the questionnaire", body)
                    process.assert_not_called()
                    registry.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
