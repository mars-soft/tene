from __future__ import annotations

from dataclasses import dataclass
import json
import os
import pathlib
import platform
import socket
from typing import Any, Mapping


@dataclass(frozen=True)
class MachinePeer:
    id: str
    machine_name: str
    short_name: str
    url: str
    current: bool


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    drop_dir: pathlib.Path
    log_file: pathlib.Path
    history_file: pathlib.Path
    machine_name: str
    short_name: str
    tailscale_hostname: str
    enable_clipboard: bool
    enable_notifications: bool
    config_file: str
    peers: tuple[MachinePeer, ...] = ()


def _expand(raw: str | pathlib.Path) -> pathlib.Path:
    return pathlib.Path(os.path.expandvars(os.path.expanduser(str(raw))))


def _flag(val: str | None, default: bool) -> bool:
    if val is None or val == "":
        return default
    return val.strip().lower() not in ("0", "false", "no", "off")


def _default_config_candidates(env: Mapping[str, str], cwd: pathlib.Path, sys_name: str) -> list[pathlib.Path]:
    candidates = [cwd / "config.local.json"]
    if sys_name == "Windows":
        appdata = env.get("APPDATA", "").strip()
        if appdata:
            candidates.append(pathlib.Path(appdata) / "tene" / "config.json")
    xdg = env.get("XDG_CONFIG_HOME", "").strip()
    candidates.append((_expand(xdg) if xdg else _expand("~/.config")) / "tene" / "config.json")
    return candidates


def _default_log_file(env: Mapping[str, str], sys_name: str) -> pathlib.Path:
    if sys_name == "Windows":
        local_app = env.get("LOCALAPPDATA", "").strip()
        if local_app:
            return pathlib.Path(local_app) / "tene" / "server.log"
    xdg_state = env.get("XDG_STATE_HOME", "").strip()
    return (_expand(xdg_state) if xdg_state else _expand("~/.local/state")) / "tene" / "server.log"


def _find_config_path(env: Mapping[str, str], cwd: pathlib.Path, sys_name: str) -> pathlib.Path | None:
    explicit = env.get("TENE_CONFIG", "").strip()
    if explicit:
        path = _expand(explicit)
        return path if path.is_file() else None
    for candidate in _default_config_candidates(env, cwd, sys_name):
        if candidate.is_file():
            return candidate
    return None


def _pick_machine(data: Mapping[str, Any], local_host: str, wanted: str) -> tuple[str, dict[str, Any]]:
    machines = data.get("machines")
    if not isinstance(machines, dict):
        return "", {}
    if wanted:
        entry = machines.get(wanted)
        if isinstance(entry, dict):
            return wanted, entry
    names = {local_host.lower(), local_host.split(".")[0].lower()}
    for key, entry in machines.items():
        if not isinstance(entry, dict):
            continue
        host = str(entry.get("hostname", "")).strip().lower()
        entry_names = {key.lower()}
        if host:
            entry_names.add(host)
            entry_names.add(host.split(".")[0])
        if names & entry_names:
            return key, entry
    return "", {}


def _build_peers(data: Mapping[str, Any], current_key: str, default_host: str, default_port: int) -> tuple[MachinePeer, ...]:
    machines = data.get("machines")
    if not isinstance(machines, dict):
        return ()
    peers: list[MachinePeer] = []
    for key, entry in machines.items():
        if not isinstance(entry, dict):
            continue
        ts = str(entry.get("tailscale_hostname") or "").strip().rstrip("/")
        if ts:
            url = ts if ts.startswith(("http://", "https://")) else f"https://{ts}"
        else:
            ehost = str(entry.get("host") or default_host).strip() or "127.0.0.1"
            eport = int(entry.get("port") or default_port)
            url = f"http://{ehost}:{eport}"
        mname = str(entry.get("machine_name") or entry.get("hostname") or key).strip()
        sname = str(entry.get("short_name") or mname).strip()
        peers.append(
            MachinePeer(
                id=str(key),
                machine_name=mname,
                short_name=sname,
                url=url,
                current=(str(key) == current_key),
            )
        )
    return tuple(peers)


def load_config(
    env: Mapping[str, str] | None = None,
    cwd: pathlib.Path | None = None,
    hostname: str | None = None,
    system_name: str | None = None,
) -> Config:
    env_map = os.environ if env is None else env
    work_dir = pathlib.Path.cwd() if cwd is None else pathlib.Path(cwd)
    sys_name = platform.system() if system_name is None else system_name
    local_host = (socket.gethostname() if hostname is None else hostname).strip() or "localhost"

    cfg_path = _find_config_path(env_map, work_dir, sys_name)
    raw: dict[str, Any] = {}
    if cfg_path is not None:
        loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded

    merged = {k: v for k, v in raw.items() if k != "machines"}
    matched_key, matched_entry = _pick_machine(raw, local_host, env_map.get("TENE_MACHINE", "").strip())
    merged.update(matched_entry)

    host = (env_map.get("TENE_HOST") or env_map.get("PHONE_DROP_HOST") or merged.get("host") or "127.0.0.1").strip()
    port = int(env_map.get("TENE_PORT") or env_map.get("PHONE_DROP_PORT") or merged.get("port") or 8787)
    drop_dir = _expand(
        env_map.get("TENE_DIR") or env_map.get("PHONE_DROP_DIR") or merged.get("drop_dir") or "~/Pictures/Tene"
    )
    log_file = _expand(
        env_map.get("TENE_LOG_FILE") or merged.get("log_file") or _default_log_file(env_map, sys_name)
    )
    history_file = _expand(
        env_map.get("TENE_HISTORY_FILE") or merged.get("history_file") or (drop_dir / "history.log")
    )
    machine_name = (
        env_map.get("TENE_MACHINE_NAME")
        or env_map.get("PHONE_DROP_MACHINE_NAME")
        or str(merged.get("machine_name") or "").strip()
        or local_host.split(".")[0]
    )
    default_short = "Tene Mac" if sys_name == "Darwin" else ("Tene PC" if sys_name == "Windows" else "Tene")
    short_name = (
        env_map.get("TENE_NAME")
        or env_map.get("PHONE_DROP_NAME")
        or str(merged.get("short_name") or "").strip()
        or default_short
    )
    tailscale_hostname = (
        env_map.get("TENE_TAILSCALE_HOST") or str(merged.get("tailscale_hostname") or "").strip()
    )
    peers = _build_peers(raw, matched_key, host, port)

    return Config(
        host=host,
        port=port,
        drop_dir=drop_dir,
        log_file=log_file,
        history_file=history_file,
        machine_name=machine_name,
        short_name=short_name,
        tailscale_hostname=tailscale_hostname,
        enable_clipboard=_flag(env_map.get("TENE_CLIPBOARD"), True),
        enable_notifications=_flag(env_map.get("TENE_NOTIFICATIONS"), True),
        config_file=str(cfg_path) if cfg_path else "",
        peers=peers,
    )
