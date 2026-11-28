"""Read-only Windows checks; assessments remain available on other hosts."""

import ctypes
import json
import platform
import subprocess

from flask import Blueprint


step2 = Blueprint("step2", __name__)
WINDOWS_REQUIRED = (
    "Not checked. These device checks require Windows on the computer running "
    "Safeguard Audit. You can continue to the questionnaire."
)


def _powershell_json(command):
    if platform.system() != "Windows":
        return None
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; " + command + " | ConvertTo-Json -Depth 4 -Compress"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _records(value):
    if isinstance(value, dict):
        return [value]
    return value if isinstance(value, list) else []


def _firewall_profiles(records):
    profiles = {}
    for record in _records(records):
        if not isinstance(record, dict):
            return {}
        name, enabled = record.get("Name"), record.get("Enabled")
        if name not in ("Domain", "Private", "Public") or type(enabled) not in (bool, int):
            return {}
        if enabled not in (0, 1) or name in profiles:
            return {}
        profiles[name] = bool(enabled)
    return profiles


def firewall():
    records = _powershell_json("Get-NetFirewallProfile | Select-Object Name, Enabled")
    profiles = _firewall_profiles(records)
    if len(profiles) != 3:
        return "Windows Firewall: Not checked. All three network profiles could not be read."
    off = [name for name, enabled in profiles.items() if not enabled]
    if not off:
        return "Met. Windows Firewall is on for every network type."
    if len(off) == 3:
        return "Not met. Windows Firewall is off for every network type."
    return "Partially met. Windows Firewall is off for the following profile(s): " + ", ".join(off)


def _definition_age(value):
    if type(value) is int and 0 <= value < 65535:
        return f"Microsoft Defender definitions age: {value} day(s). Review against your update policy."
    return "Microsoft Defender definitions: Not checked. No usable update age was reported."


def _defender_status(data):
    if not isinstance(data, dict):
        return "Antivirus protection and definitions: Not checked. Status could not be read."
    fields = (("AntivirusEnabled", "Microsoft Defender antivirus"),
              ("RealTimeProtectionEnabled", "Microsoft Defender real-time protection"))
    lines = []
    for field, label in fields:
        value = data.get(field)
        state = ("Enabled" if value else "Disabled") if type(value) is bool else "Not checked"
        lines.append(f"{label}: {state}.")
    lines.append(_definition_age(data.get("AntivirusSignatureAge")))
    return "\n".join(lines)


def antivirus():
    registered = _powershell_json(
        "Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct "
        "| Select-Object displayName"
    )
    names = [record["displayName"] for record in _records(registered)
             if isinstance(record, dict) and isinstance(record.get("displayName"), str)
             and record["displayName"].strip()]
    defender = _powershell_json(
        "Get-MpComputerStatus | Select-Object AntivirusEnabled, "
        "RealTimeProtectionEnabled, AntivirusSignatureAge"
    )
    inventory = ""
    if names:
        inventory = ("Registered antivirus products: " + ", ".join(names)
                     + ". Registration alone does not verify protection.\n")
    return inventory + _defender_status(defender)


@step2.route("/firewallantivirus", methods=["GET"])
def double_scan():
    if platform.system() != "Windows":
        return WINDOWS_REQUIRED
    return firewall() + "\n" + antivirus()


@step2.route("/update", methods=["GET"])
def update():
    if platform.system() != "Windows":
        return WINDOWS_REQUIRED
    data = _powershell_json(
        "Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 1 "
        "-Property Description, @{Name='InstalledOn'; Expression={$_.InstalledOn.ToString('yyyy-MM-dd')}}"
    )
    if not isinstance(data, dict) or not all(isinstance(data.get(key), str) and data[key].strip()
                                             for key in ("Description", "InstalledOn")):
        return "Windows updates: Not checked. No usable installed-update record was returned."
    return f"Most recent installed update: {data['Description']}\nInstalled on: {data['InstalledOn']}"


def _remote_desktop_status():
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Control\Terminal Server") as key:
            value, _ = winreg.QueryValueEx(key, "fDenyTSConnections")
        if value not in (0, 1):
            return "Remote Desktop: Not checked. The registry value was not recognized."
        return "Remote Desktop is ENABLED." if value == 0 else "Remote Desktop is DISABLED."
    except (ImportError, OSError, AttributeError):
        return "Remote Desktop: Not checked. Its configuration could not be read."


def _administrator_status():
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (OSError, AttributeError):
        return "Administrator privileges: Not checked. The current process could not be queried."
    return "User is running as an admin." if is_admin else "User is not an admin."


@step2.route("/access", methods=["GET"])
def access():
    if platform.system() != "Windows":
        return WINDOWS_REQUIRED
    return _remote_desktop_status() + "\n" + _administrator_status()
