#figure out skip button + how to go to next page

from flask import Blueprint, render_template, request, jsonify
import mysql.connector
import subprocess
import json
import ctypes
import winreg

step2 = Blueprint('step2', __name__)

db_config = {
    'host': 'localhost',
    'user': 'root',
    'password' : '111903',
    'database' : 'auditing'
}


def firewall():
    cmd = "Get-NetFirewallProfile | Select-Object Name, Enabled | ConvertTo-Json"
    data = ""
    count = 0
    off = []
    try:
            result = subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True, check=True)
            profiles = json.loads(result.stdout)
                    
            if isinstance(profiles, dict):
                profiles = [profiles]  

            for profile in profiles:
                if profile['Enabled'] == 1:
                    count += 1
                else:
                    off.append(profile["Name"])
            match count:
                case 0:
                      data = "Not met. Windows Firewall is off for every network type."
                case 1 | 2:
                      data = (f"Partially met. Windows Firewall is off for the following profile(s): ")
                      data += ", ".join(str(item)for item in off)
                case 3: data = "Met. Windows Firewall is on for every network type."
    except subprocess.CalledProcessError as e:
        data += (f"Failed to query Windows Firewall: {e}")
    
    return data

def antivirus():
    data = ""
    ps_command = (
        "Get-CimInstance -Namespace root/SecurityCenter2 "
        "-ClassName AntiVirusProduct | "
        "Select-Object displayName, productState | "
        "ConvertTo-Json"
    )

    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_command],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0 or not result.stdout.strip():
        return jsonify({"antivirus": [], "error": result.stderr.strip()})

    data = json.loads(result.stdout)
    av_list = [data] if isinstance(data, dict) else data

    decoded_results = []
    for av in av_list:
        state = av.get("productState", 0)
        scanner_byte = (state >> 8) & 0xFF
        signature_byte = (state >> 16) & 0xFF

        decoded_results.append({
            "displayName": av.get("displayName"),
            "status": (
                "Enabled" if scanner_byte in (0x10, 0x11) else "Disabled"
            ),
            "definitions": (
                "Up to Date" if signature_byte == 0x00 else "Out of Date"
            ),
        })

    return decoded_results


@step2.route("/firewallantivirus", methods=["GET"])
def double_scan():
    data = ""
    data1 = firewall()
    data2 = antivirus()
    data += data1
    for i in data2:
        data += "\nAntivirus: " + i["displayName"]
        data += "\n Status: " + i["status"]
        data += "\nCurrency: " + i["definitions"]
    return data


@step2.route("/update", methods=["GET"])
def update():
    cmd = 'powershell "(Get-HotFix | Sort-Object -Property InstalledOn -Descending | Select-Object -First 1 | Format-List -Property Description, InstalledOn)"'
    output = subprocess.check_output(cmd, shell=True, text=True).strip()
    return output

@step2.route("/access", methods=["GET"])
def access():
    registry_path = r"SYSTEM\\CurrentControlSet\\Control\\Terminal Server"
    value_name = "fDenyTSConnections"
    data = ""
    
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, registry_path) as key:
            value, reg_type = winreg.QueryValueEx(key, value_name)
            
            if value == 0:
                data += "Remote Desktop is ENABLED."
            else:
                data += "Remote Desktop is DISABLED."
                
    except FileNotFoundError:
        data = "Registry key or value not found. This might not be a standard Windows environment."
    except PermissionError:
        data = "Permission denied. Try running the script as an Administrator."
    except Exception as e:
        data = (f"An error occurred: {e}")

    info = (f"number: {ctypes.windll.shell32.IsUserAnAdmin()}")

    if info == 0:
        admin = "\nUser is not an admin."
    else:
        admin = "\nUser is running as an admin."

    return data + "\n" + admin