from __future__ import annotations

import json
import pathlib
import platform
import shutil
import socket
import subprocess
import sys
from xml.sax.saxutils import escape as xml_escape

from .config import Config


def _find_tailscale() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    mac_bin = pathlib.Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    if mac_bin.is_file():
        return str(mac_bin)
    return None


def detect_tailscale_dns_name() -> str:
    ts = _find_tailscale()
    if not ts:
        return ""
    try:
        proc = subprocess.run(
            [ts, "status", "--json"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if proc.returncode != 0:
            return ""
        data = json.loads(proc.stdout)
        dns = str(data.get("Self", {}).get("DNSName", "")).strip().rstrip(".")
        return dns
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""


def init_local_config(
    config: Config,
    *,
    machine_key: str | None = None,
    machine_name: str | None = None,
    short_name: str | None = None,
    port: int | None = None,
    drop_dir: str | None = None,
    tailscale_https_port: int | None = None,
    tailscale_hostname: str | None = None,
    force: bool = False,
) -> dict[str, pathlib.Path]:
    config.config_dir.mkdir(parents=True, exist_ok=True)
    local_host = socket.gethostname().strip() or "localhost"
    host_short = local_host.split(".")[0]
    key = (machine_key or host_short).strip().lower()
    resolved_name = machine_name or config.machine_name or host_short
    resolved_short = short_name or config.short_name
    resolved_port = port if port is not None else config.port
    resolved_drop = drop_dir or str(config.drop_dir)
    resolved_ts_port = (
        tailscale_https_port if tailscale_https_port is not None else config.tailscale_https_port
    )
    resolved_ts_host = (
        tailscale_hostname
        if tailscale_hostname is not None
        else (config.tailscale_hostname or detect_tailscale_dns_name())
    )

    cfg_path = config.config_dir / "config.json"
    machines_path = config.config_dir / "machines.json"
    tailscale_path = config.config_dir / "tailscale.json"

    if not cfg_path.exists() or force:
        cfg_data = {
            "host": config.host,
            "port": resolved_port,
            "drop_dir": resolved_drop,
            "log_dir": str(config.log_dir),
            "max_upload_mb": config.max_upload_mb,
        }
        cfg_path.write_text(json.dumps(cfg_data, indent=2) + "\n", encoding="utf-8")

    existing_machines: dict[str, object] = {}
    if machines_path.is_file():
        try:
            loaded = json.loads(machines_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing_machines = loaded
        except ValueError:
            pass
    if key not in existing_machines or force:
        existing_machines[key] = {
            "hostname": local_host,
            "machine_name": resolved_name,
            "short_name": resolved_short,
            "host": config.host,
            "port": resolved_port,
            "drop_dir": resolved_drop,
        }
        machines_path.write_text(json.dumps(existing_machines, indent=2) + "\n", encoding="utf-8")

    existing_ts: dict[str, object] = {}
    if tailscale_path.is_file():
        try:
            loaded_ts = json.loads(tailscale_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ts, dict):
                existing_ts = loaded_ts
        except ValueError:
            pass
    ts_machines = existing_ts.get("machines")
    if not isinstance(ts_machines, dict):
        ts_machines = {}
    if key not in ts_machines or force:
        ts_machines[key] = {
            "enabled": bool(resolved_ts_host),
            "hostname": resolved_ts_host,
            "https_port": resolved_ts_port,
        }
        existing_ts["enabled"] = bool(resolved_ts_host)
        existing_ts["https_port"] = resolved_ts_port
        existing_ts["machines"] = ts_machines
        tailscale_path.write_text(json.dumps(existing_ts, indent=2) + "\n", encoding="utf-8")

    return {
        "config": cfg_path,
        "machines": machines_path,
        "tailscale": tailscale_path,
    }


def render_systemd_unit(config: Config, executable: str) -> str:
    return (
        "[Unit]\n"
        "Description=Tene Instant Clipboard and Screenshot Receiver\n"
        "After=graphical-session.target network.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"Environment=TENE_CONFIG_DIR={config.config_dir}\n"
        f"ExecStart={executable}\n"
        "Restart=always\n"
        "RestartSec=2\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def render_launchd_plist(config: Config, executable: str, label: str = "dev.tene.server") -> str:
    py = xml_escape(sys.executable)
    exe = xml_escape(executable)
    cfg_dir = xml_escape(str(config.config_dir))
    out_log = xml_escape(str(config.log_dir / "launchd.out.log"))
    err_log = xml_escape(str(config.log_dir / "launchd.err.log"))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "    <key>Label</key>\n"
        f"    <string>{xml_escape(label)}</string>\n"
        "    <key>ProgramArguments</key>\n"
        "    <array>\n"
        f"        <string>{py}</string>\n"
        f"        <string>{exe}</string>\n"
        "    </array>\n"
        "    <key>EnvironmentVariables</key>\n"
        "    <dict>\n"
        "        <key>TENE_CONFIG_DIR</key>\n"
        f"        <string>{cfg_dir}</string>\n"
        "        <key>PATH</key>\n"
        "        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>\n"
        "    </dict>\n"
        "    <key>RunAtLoad</key>\n"
        "    <true/>\n"
        "    <key>KeepAlive</key>\n"
        "    <true/>\n"
        "    <key>StandardOutPath</key>\n"
        f"    <string>{out_log}</string>\n"
        "    <key>StandardErrorPath</key>\n"
        f"    <string>{err_log}</string>\n"
        "</dict>\n"
        "</plist>\n"
    )


def install_service(config: Config, executable: str, dry_run: bool = False) -> pathlib.Path:
    config.log_dir.mkdir(parents=True, exist_ok=True)
    if platform.system() == "Darwin":
        plist_path = pathlib.Path.home() / "Library" / "LaunchAgents" / "dev.tene.server.plist"
        content = render_launchd_plist(config, executable)
        if not dry_run:
            plist_path.parent.mkdir(parents=True, exist_ok=True)
            plist_path.write_text(content, encoding="utf-8")
            subprocess.run(["launchctl", "unload", str(plist_path)], check=False)
            subprocess.run(["launchctl", "load", str(plist_path)], check=False)
        return plist_path
    unit_path = pathlib.Path.home() / ".config" / "systemd" / "user" / "tene.service"
    content = render_systemd_unit(config, executable)
    if not dry_run:
        unit_path.parent.mkdir(parents=True, exist_ok=True)
        unit_path.write_text(content, encoding="utf-8")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        subprocess.run(["systemctl", "--user", "enable", "--now", "tene.service"], check=False)
    return unit_path


def setup_tailscale(config: Config, dry_run: bool = False) -> list[str]:
    ts = _find_tailscale() or "tailscale"
    target = f"http://{config.host}:{config.port}"
    cmd = [ts, "serve", "--bg", f"--https={config.tailscale_https_port}", target]
    if not dry_run:
        subprocess.run(cmd, check=True)
    return cmd
