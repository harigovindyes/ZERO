"""
tools/system_tools.py — Windows system tools for ZERO.

Provides:
  - System information (CPU, RAM, disk, battery, GPU, Windows version)
  - Power controls (lock, sleep, shutdown, restart, hibernate)
  - Volume / audio controls
  - Display brightness (where supported)
  - Screenshot
  - Clipboard
  - Network information
  - Process management

Uses native Windows APIs where possible, avoiding fragile shell hacks.
"""

from __future__ import annotations

import os
import ctypes
import subprocess
import platform
import time
import json
from pathlib import Path
from typing import Any

from core.tools import Tool, ToolParameter, ToolResult, ToolResultStatus, SafetyLevel
from logger import logger


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def _run_ps(script: str, timeout: float = 10.0) -> str:
    """Runs a PowerShell snippet and returns stdout."""
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True, text=True, timeout=timeout,
            startupinfo=startupinfo,
        )
        return result.stdout.strip()
    except (subprocess.TimeoutExpired, Exception) as e:
        logger.error(f"PowerShell command failed: {e}")
        return ""


def _format_size(size_bytes) -> str:
    size_bytes = int(size_bytes)
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 ** 2:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 ** 3:
        return f"{size_bytes / (1024 ** 2):.1f} MB"
    else:
        return f"{size_bytes / (1024 ** 3):.2f} GB"


# ------------------------------------------------------------------ #
# System Information Tool                                              #
# ------------------------------------------------------------------ #

class SystemInfoTool(Tool):
    @property
    def name(self) -> str:
        return "system_info"

    @property
    def description(self) -> str:
        return "Get system information: CPU, RAM, disk, battery, GPU, Windows version."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("metric", "What to check: 'cpu', 'memory', 'disk', 'battery', 'gpu', 'all'",
                          default="all", required=False,
                          enum=["cpu", "memory", "disk", "battery", "gpu", "all", "version"]),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        metric = params.get("metric", "all")
        info = {}
        lines = []

        if metric in ("all", "version"):
            info["os"] = f"{platform.system()} {platform.release()}"
            info["os_version"] = platform.version()
            info["machine"] = platform.machine()
            info["hostname"] = platform.node()
            lines.append(f"OS: {info['os']} (Build {info['os_version']})")
            lines.append(f"Machine: {info['machine']}")
            lines.append(f"Hostname: {info['hostname']}")

        if metric in ("all", "cpu"):
            cpu_script = """
            $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
            $load = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
            @{Name=$cpu.Name; Cores=$cpu.NumberOfCores; Threads=$cpu.NumberOfLogicalProcessors; Load=[math]::Round($load,1)} | ConvertTo-Json
            """
            raw = _run_ps(cpu_script)
            if raw:
                try:
                    cpu = json.loads(raw)
                    info["cpu"] = cpu
                    lines.append(f"CPU: {cpu.get('Name', 'Unknown')}")
                    lines.append(f"  Cores: {cpu.get('Cores', '?')} / Threads: {cpu.get('Threads', '?')}")
                    lines.append(f"  Usage: {cpu.get('Load', '?')}%")
                except json.JSONDecodeError:
                    lines.append("CPU: Unable to read")

        if metric in ("all", "memory"):
            mem_script = """
            $os = Get-CimInstance Win32_OperatingSystem
            @{Total=$os.TotalVisibleMemorySize*1024; Free=$os.FreePhysicalMemory*1024; Used=($os.TotalVisibleMemorySize-$os.FreePhysicalMemory)*1024} | ConvertTo-Json
            """
            raw = _run_ps(mem_script)
            if raw:
                try:
                    mem = json.loads(raw)
                    total = int(mem.get("Total", 0))
                    used = int(mem.get("Used", 0))
                    pct = round(used / total * 100, 1) if total else 0
                    info["memory"] = mem
                    lines.append(f"RAM: {_format_size(used)} / {_format_size(total)} ({pct}%)")
                except (json.JSONDecodeError, ValueError):
                    lines.append("RAM: Unable to read")

        if metric in ("all", "disk"):
            disk_script = """
            Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" |
            Select-Object DeviceID, Size, FreeSpace |
            ConvertTo-Json
            """
            raw = _run_ps(disk_script)
            if raw:
                try:
                    disks = json.loads(raw)
                    if isinstance(disks, dict):
                        disks = [disks]
                    info["disks"] = disks
                    for d in disks:
                        total = int(d.get("Size", 0))
                        free = int(d.get("FreeSpace", 0))
                        used = total - free
                        pct = round(used / total * 100, 1) if total else 0
                        lines.append(
                            f"Disk {d.get('DeviceID', '?')}: "
                            f"{_format_size(free)} free / {_format_size(total)} ({pct}% used)"
                        )
                except (json.JSONDecodeError, ValueError):
                    lines.append("Disk: Unable to read")

        if metric in ("all", "battery"):
            bat_script = """
            $bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($bat) {
                @{Level=$bat.EstimatedChargeRemaining; Status=$bat.BatteryStatus; Runtime=$bat.EstimatedRunTime} | ConvertTo-Json
            } else { "none" }
            """
            raw = _run_ps(bat_script)
            if raw and raw != "none":
                try:
                    bat = json.loads(raw)
                    info["battery"] = bat
                    level = bat.get("Level", "?")
                    status_map = {1: "Discharging", 2: "AC Power", 3: "Fully Charged",
                                  4: "Low", 5: "Critical", 6: "Charging"}
                    status = status_map.get(bat.get("Status", 0), "Unknown")
                    lines.append(f"Battery: {level}% ({status})")
                except (json.JSONDecodeError, ValueError):
                    lines.append("Battery: Unable to read")
            elif metric == "battery":
                lines.append("No battery detected (desktop PC).")

        if metric in ("all", "gpu"):
            gpu_script = """
            Get-CimInstance Win32_VideoController |
            Select-Object Name, AdapterRAM, DriverVersion |
            ConvertTo-Json
            """
            raw = _run_ps(gpu_script)
            if raw:
                try:
                    gpus = json.loads(raw)
                    if isinstance(gpus, dict):
                        gpus = [gpus]
                    info["gpu"] = gpus
                    for g in gpus:
                        ram = g.get("AdapterRAM", 0)
                        ram_str = _format_size(ram) if ram else "Shared"
                        lines.append(
                            f"GPU: {g.get('Name', 'Unknown')} "
                            f"({ram_str}, Driver: {g.get('DriverVersion', '?')})"
                        )
                except (json.JSONDecodeError, ValueError):
                    lines.append("GPU: Unable to read")

        output = "\n".join(lines)
        print(output)
        print()

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",
            data=info,
        )


# ------------------------------------------------------------------ #
# Volume Control                                                       #
# ------------------------------------------------------------------ #

class VolumeSetTool(Tool):
    @property
    def name(self) -> str:
        return "volume_set"

    @property
    def description(self) -> str:
        return "Set the system volume to a specific percentage."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [ToolParameter("target", "Volume level (0-100)", required=True)]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        target = params.get("target", "50")
        try:
            level = int(str(target).replace("%", "").strip())
        except ValueError:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT,
                              error="Volume must be a number 0-100.")

        level = max(0, min(100, level))
        # Use PowerShell with AudioDeviceCmdlets or nircmd as fallback
        ps = f"""
        Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {{
    int _0(); int _1(); int _2(); int _3(); int _4(); int _5(); int _6();
    int SetMasterVolumeLevelScalar(float fLevel, System.Guid pguidEventContext);
    int _8();
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, System.Guid pguidEventContext);
    int GetMute(out bool pbMute);
}}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {{
    int Activate(ref System.Guid iid, int dwClsCtx, System.IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
}}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {{
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppDevice);
}}
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject {{ }}
public class Audio {{
    public static void SetVolume(float level) {{
        var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
        IMMDevice dev;
        enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
        var iid = typeof(IAudioEndpointVolume).GUID;
        object o;
        dev.Activate(ref iid, 1, System.IntPtr.Zero, out o);
        var vol = (IAudioEndpointVolume)o;
        vol.SetMasterVolumeLevelScalar(level, System.Guid.Empty);
    }}
}}
'@
[Audio]::SetVolume({level / 100.0})
"""
        _run_ps(ps)
        print(f"✓ Volume set to {level}%")
        print()
        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",
            data={"volume": level},
        )


class VolumeMuteTool(Tool):
    @property
    def name(self) -> str:
        return "volume_mute"

    @property
    def description(self) -> str:
        return "Mute the system audio."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        ps = """
        Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
    int _0(); int _1(); int _2(); int _3(); int _4(); int _5(); int _6();
    int SetMasterVolumeLevelScalar(float fLevel, System.Guid pguidEventContext);
    int _8();
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, System.Guid pguidEventContext);
    int GetMute(out bool pbMute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {
    int Activate(ref System.Guid iid, int dwClsCtx, System.IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppDevice);
}
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public class Audio {
    public static void Mute(bool mute) {
        var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
        IMMDevice dev;
        enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
        var iid = typeof(IAudioEndpointVolume).GUID;
        object o;
        dev.Activate(ref iid, 1, System.IntPtr.Zero, out o);
        var vol = (IAudioEndpointVolume)o;
        vol.SetMute(mute, System.Guid.Empty);
    }
}
'@
[Audio]::Mute($true)
"""
        _run_ps(ps)
        print("✓ Audio muted")
        print()
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


class VolumeUnmuteTool(Tool):
    @property
    def name(self) -> str:
        return "volume_unmute"

    @property
    def description(self) -> str:
        return "Unmute the system audio."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        ps = """
        Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
    int _0(); int _1(); int _2(); int _3(); int _4(); int _5(); int _6();
    int SetMasterVolumeLevelScalar(float fLevel, System.Guid pguidEventContext);
    int _8();
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, System.Guid pguidEventContext);
    int GetMute(out bool pbMute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {
    int Activate(ref System.Guid iid, int dwClsCtx, System.IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppDevice);
}
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public class Audio {
    public static void Mute(bool mute) {
        var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
        IMMDevice dev;
        enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
        var iid = typeof(IAudioEndpointVolume).GUID;
        object o;
        dev.Activate(ref iid, 1, System.IntPtr.Zero, out o);
        var vol = (IAudioEndpointVolume)o;
        vol.SetMute(mute, System.Guid.Empty);
    }
}
'@
[Audio]::Mute($false)
"""
        _run_ps(ps)
        print("✓ Audio unmuted")
        print()
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


# ------------------------------------------------------------------ #
# Power Controls                                                       #
# ------------------------------------------------------------------ #

class SystemLockTool(Tool):
    @property
    def name(self) -> str:
        return "system_lock"

    @property
    def description(self) -> str:
        return "Lock the computer."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        print("Locking computer...")
        ctypes.windll.user32.LockWorkStation()
        return ToolResult(status=ToolResultStatus.SUCCESS, message="✓ Computer locked.")


class SystemSleepTool(Tool):
    @property
    def name(self) -> str:
        return "system_sleep"

    @property
    def description(self) -> str:
        return "Put the computer to sleep."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.SYSTEM_CRITICAL

    def execute(self, **params) -> ToolResult:
        print("Putting computer to sleep...")
        # SetSuspendState(hibernate=False, forceCritical=False, disableWakeEvent=False)
        _run_ps("Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Application]::SetSuspendState('Suspend', $false, $false)")
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


class SystemShutdownTool(Tool):
    @property
    def name(self) -> str:
        return "system_shutdown"

    @property
    def description(self) -> str:
        return "Shut down the computer."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.SYSTEM_CRITICAL

    def execute(self, **params) -> ToolResult:
        print("Shutting down...")
        subprocess.run(["shutdown", "/s", "/t", "5"], check=False)
        return ToolResult(status=ToolResultStatus.SUCCESS, message="Computer shutting down in 5 seconds.")


class SystemRestartTool(Tool):
    @property
    def name(self) -> str:
        return "system_restart"

    @property
    def description(self) -> str:
        return "Restart the computer."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.SYSTEM_CRITICAL

    def execute(self, **params) -> ToolResult:
        print("Restarting...")
        subprocess.run(["shutdown", "/r", "/t", "5"], check=False)
        return ToolResult(status=ToolResultStatus.SUCCESS, message="Computer restarting in 5 seconds.")


class SystemHibernateTool(Tool):
    @property
    def name(self) -> str:
        return "system_hibernate"

    @property
    def description(self) -> str:
        return "Hibernate the computer."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.SYSTEM_CRITICAL

    def execute(self, **params) -> ToolResult:
        print("Hibernating...")
        _run_ps("Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Application]::SetSuspendState('Hibernate', $false, $false)")
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


# ------------------------------------------------------------------ #
# Screenshot                                                           #
# ------------------------------------------------------------------ #

class ScreenshotTool(Tool):
    @property
    def name(self) -> str:
        return "screenshot"

    @property
    def description(self) -> str:
        return "Take a screenshot and save it to the Desktop."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        import datetime

        desktop = Path.home() / "Desktop"
        onedrive_desktop = Path.home() / "OneDrive" / "Desktop"
        if onedrive_desktop.exists():
            desktop = onedrive_desktop

        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        filename = f"Screenshot_{timestamp}.png"
        filepath = desktop / filename

        ps = f"""
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $screens = [System.Windows.Forms.Screen]::AllScreens
        $bounds = [System.Drawing.Rectangle]::Empty
        foreach($s in $screens) {{ $bounds = [System.Drawing.Rectangle]::Union($bounds, $s.Bounds) }}
        $bmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
        $bmp.Save('{filepath}')
        $g.Dispose()
        $bmp.Dispose()
        """
        _run_ps(ps, timeout=15.0)

        if filepath.exists():
            print(f'✓ Screenshot saved as "{filename}"')
            print()
            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message="",
                data={"path": str(filepath)},
            )
        else:
            print("Failed to capture screenshot.")
            print()
            return ToolResult(
                status=ToolResultStatus.EXECUTION_ERROR,
                error="Screenshot capture failed.",
            )


# ------------------------------------------------------------------ #
# Clipboard                                                            #
# ------------------------------------------------------------------ #

class ClipboardReadTool(Tool):
    @property
    def name(self) -> str:
        return "clipboard_read"

    @property
    def description(self) -> str:
        return "Read text from the clipboard."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        raw = _run_ps("Get-Clipboard")
        if raw:
            print(f"Clipboard contents:\n{raw}")
            print()
            return ToolResult(status=ToolResultStatus.SUCCESS, message="",
                              data={"text": raw})
        else:
            print("Clipboard is empty.")
            print()
            return ToolResult(status=ToolResultStatus.SUCCESS,
                              message="", data={"text": ""})


class ClipboardWriteTool(Tool):
    @property
    def name(self) -> str:
        return "clipboard_write"

    @property
    def description(self) -> str:
        return "Write text to the clipboard."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [ToolParameter("target", "Text to copy to clipboard", required=True)]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        text = params.get("target", "")
        # Escape for PowerShell
        escaped = text.replace("'", "''")
        _run_ps(f"Set-Clipboard -Value '{escaped}'")
        print("✓ Copied to clipboard.")
        print()
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


class ClipboardClearTool(Tool):
    @property
    def name(self) -> str:
        return "clipboard_clear"

    @property
    def description(self) -> str:
        return "Clear the clipboard."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        _run_ps("Set-Clipboard -Value $null")
        print("✓ Clipboard cleared.")
        print()
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


# ------------------------------------------------------------------ #
# Network Information                                                  #
# ------------------------------------------------------------------ #

class NetworkInfoTool(Tool):
    @property
    def name(self) -> str:
        return "network_info"

    @property
    def description(self) -> str:
        return "Show network status, Wi-Fi info, and connectivity."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        lines = []

        # Connectivity test
        ping_result = subprocess.run(
            ["ping", "-n", "1", "-w", "2000", "8.8.8.8"],
            capture_output=True, text=True, timeout=5,
        )
        connected = ping_result.returncode == 0
        lines.append(f"Internet: {'✓ Connected' if connected else '✗ Not connected'}")

        # Network adapters
        net_script = """
        Get-NetAdapter -Physical -ErrorAction SilentlyContinue |
        Where-Object { $_.Status -eq 'Up' } |
        Select-Object Name, InterfaceDescription, LinkSpeed, MacAddress |
        ConvertTo-Json
        """
        raw = _run_ps(net_script)
        if raw:
            try:
                adapters = json.loads(raw)
                if isinstance(adapters, dict):
                    adapters = [adapters]
                for a in adapters:
                    lines.append(
                        f"  {a.get('Name', '?')}: {a.get('InterfaceDescription', '?')} "
                        f"({a.get('LinkSpeed', '?')})"
                    )
            except json.JSONDecodeError:
                pass

        # Wi-Fi SSID
        wifi_result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True, text=True, timeout=5,
        )
        if wifi_result.returncode == 0:
            for line in wifi_result.stdout.splitlines():
                line = line.strip()
                if line.startswith("SSID") and "BSSID" not in line:
                    ssid = line.split(":", 1)[1].strip() if ":" in line else ""
                    if ssid:
                        lines.append(f"Wi-Fi Network: {ssid}")
                elif line.startswith("Signal"):
                    signal = line.split(":", 1)[1].strip() if ":" in line else ""
                    if signal:
                        lines.append(f"Signal Strength: {signal}")

        # IP addresses
        ip_script = """
        Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -ne '127.0.0.1' -and $_.PrefixOrigin -ne 'WellKnown' } |
        Select-Object IPAddress, InterfaceAlias |
        ConvertTo-Json
        """
        raw = _run_ps(ip_script)
        if raw:
            try:
                ips = json.loads(raw)
                if isinstance(ips, dict):
                    ips = [ips]
                for ip in ips:
                    lines.append(f"IP: {ip.get('IPAddress', '?')} ({ip.get('InterfaceAlias', '?')})")
            except json.JSONDecodeError:
                pass

        output = "\n".join(lines)
        print(output)
        print()

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",
            data={"connected": connected},
        )


# ------------------------------------------------------------------ #
# Process Management                                                   #
# ------------------------------------------------------------------ #

class ProcessListTool(Tool):
    @property
    def name(self) -> str:
        return "process_list"

    @property
    def description(self) -> str:
        return "List running applications and processes."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        ps = """
        Get-Process | Where-Object { $_.MainWindowTitle -ne '' } |
        Select-Object ProcessName, Id, @{N='Memory_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}}, MainWindowTitle |
        Sort-Object Memory_MB -Descending |
        Select-Object -First 20 |
        ConvertTo-Json
        """
        raw = _run_ps(ps)
        if not raw:
            print("Unable to list processes.")
            print()
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error="Failed to get process list.")

        try:
            procs = json.loads(raw)
            if isinstance(procs, dict):
                procs = [procs]
        except json.JSONDecodeError:
            print("Unable to parse process list.")
            print()
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error="Failed to parse process list.")

        lines = ["Running Applications:"]
        lines.append("")
        for idx, p in enumerate(procs, 1):
            name = p.get("MainWindowTitle", p.get("ProcessName", "?"))
            mem = p.get("Memory_MB", 0)
            lines.append(f"  {idx}. {name}  ({mem} MB)")
        lines.append("")

        print("\n".join(lines))

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",
            data={"count": len(procs), "processes": procs},
        )


class ProcessTopTool(Tool):
    @property
    def name(self) -> str:
        return "process_top"

    @property
    def description(self) -> str:
        return "Show the processes using the most CPU or the most memory (RAM)."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("metric", "Rank by: 'cpu' (default) or 'memory'/'ram'",
                          default="cpu", required=False, enum=["cpu", "memory"]),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        metric = str(params.get("metric", "cpu") or "cpu").lower()
        by_memory = metric in ("memory", "ram")

        if by_memory:
            heading = "Top Processes by Memory (RAM):"
            ps = """
            Get-Process | Sort-Object -Property WorkingSet64 -Descending |
            Select-Object -First 10 ProcessName, Id,
            @{N='CPU_s';E={[math]::Round($_.CPU,1)}},
            @{N='Memory_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}} |
            ConvertTo-Json
            """
        else:
            heading = "Top Processes by CPU:"
            ps = """
            Get-Process | Sort-Object CPU -Descending |
            Select-Object -First 10 ProcessName, Id,
            @{N='CPU_s';E={[math]::Round($_.CPU,1)}},
            @{N='Memory_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}} |
            ConvertTo-Json
            """

        raw = _run_ps(ps)
        if not raw:
            print("Unable to get process data.")
            print()
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error="Failed to get process data.")

        try:
            procs = json.loads(raw)
            if isinstance(procs, dict):
                procs = [procs]
        except json.JSONDecodeError:
            print("Unable to parse process data.")
            print()
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error="Failed to parse process data.")

        lines = [heading]
        lines.append("")
        for idx, p in enumerate(procs, 1):
            name = p.get("ProcessName", "?")
            cpu = p.get("CPU_s", 0)
            mem = p.get("Memory_MB", 0)
            lines.append(f"  {idx}. {name}  (CPU: {cpu}s, RAM: {mem} MB)")
        lines.append("")

        print("\n".join(lines))

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",  # Printed above; keeps CLI output identical to v0.6.1
            data={"processes": procs, "metric": "memory" if by_memory else "cpu"},
        )


class ProcessCloseTool(Tool):
    @property
    def name(self) -> str:
        return "process_close"

    @property
    def description(self) -> str:
        return "Close a running application by name."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [ToolParameter("target", "Application name to close", required=True)]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.DESTRUCTIVE

    def execute(self, **params) -> ToolResult:
        target = params.get("target", "").strip()
        if not target:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT,
                              error="No application name provided.")

        # Find matching processes
        ps = f"""
        Get-Process | Where-Object {{
            $_.ProcessName -like '*{target}*' -or $_.MainWindowTitle -like '*{target}*'
        }} | Select-Object ProcessName, Id, MainWindowTitle | ConvertTo-Json
        """
        raw = _run_ps(ps)
        if not raw:
            print(f'No running application matching "{target}" found.')
            print()
            return ToolResult(status=ToolResultStatus.NOT_FOUND,
                              message=f'No running application matching "{target}" found.')

        try:
            procs = json.loads(raw)
            if isinstance(procs, dict):
                procs = [procs]
        except json.JSONDecodeError:
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error="Failed to parse process list.")

        # Close processes
        closed = []
        for p in procs:
            pid = p.get("Id", 0)
            name = p.get("ProcessName", "?")
            try:
                subprocess.run(["taskkill", "/PID", str(pid)],
                              capture_output=True, timeout=5)
                closed.append(name)
            except Exception:
                pass

        if closed:
            unique = list(set(closed))
            print(f"✓ Closed: {', '.join(unique)}")
            print()
            return ToolResult(status=ToolResultStatus.SUCCESS,
                              message="", data={"closed": unique})
        else:
            print(f'Could not close "{target}".')
            print()
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error=f"Could not close {target}.")

# ------------------------------------------------------------------ #
# Memory Tools                                                         #
# ------------------------------------------------------------------ #

class RememberFactTool(Tool):
    @property
    def name(self) -> str:
        return "remember_fact"

    @property
    def description(self) -> str:
        return "Store a useful fact or user preference in long-term memory."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("fact", "The fact or preference to remember", required=True),
            ToolParameter("category", "Category (e.g. 'preference', 'fact', 'location')", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY # Safe to read/write memory

    def execute(self, **params) -> ToolResult:
        from core.context import context_manager
        
        fact = params.get("fact", "").strip()
        category = params.get("category", "fact").strip()
        
        if not fact:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT, error="No fact provided.")
            
        context_manager.memory.add(fact, category)
        
        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message=f"Remembered: {fact}",
            data={"fact": fact, "category": category}
        )
