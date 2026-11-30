from __future__ import annotations

from dataclasses import dataclass
import json
import os
import pathlib
import platform
import socket
from typing import Any, Mapping


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    drop_dir: pathlib.Path
    log_dir: pathlib.Path
    log_file: pathlib.Path
    history_file: pathlib.Path
    machine_id: str
    machine_name: str
    short_name: str
    tailscale_enabled: bool
    tailscale_https_port: int
    tailscale_hostname: str
    max_upload_mb: int
    enable_clipboard: bool
    enable_notifications: bool
    config_dir: pathlib.Path
    loaded_files: tuple[str, ...]


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _parse_int(value: Any, default: int) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _expand_path(raw: str | pathlib.Path) -> pathlib.Path:
    return pathlib.Path(os.path.expandvars(os.path.expanduser(str(raw))))


def _parse_dotenv(path: pathlib.Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def _read_json_dict(path: pathlib.Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    return data


def resolve_config_dir(env: Mapping[str, str]) -> pathlib.Path:
    explicit = env.get("TENE_CONFIG_DIR", "").strip()
    if explicit:
        return _expand_path(explicit)
    xdg = env.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        return _expand_path(xdg) / "tene"
    return _expand_path("~/.config/tene")


def resolve_state_dir(env: Mapping[str, str]) -> pathlib.Path:
    explicit = env.get("TENE_LOG_DIR", "").strip()
    if explicit:
        return _expand_path(explicit)
    xdg = env.get("XDG_STATE_HOME", "").strip()
    if xdg:
        return _expand_path(xdg) / "tene"
    return _expand_path("~/.local/state/tene")


def _match_machine(
    machines: Mapping[str, Any],
    preferred_id: str,
    local_host: str,
) -> tuple[str, dict[str, Any]]:
    if preferred_id:
        entry = machines.get(preferred_id)
        if isinstance(entry, dict):
            return preferred_id, entry
        lowered = preferred_id.lower()
        for key, value in machines.items():
            if key.lower() == lowered and isinstance(value, dict):
                return key, value
    candidates = {local_host.lower(), local_host.split(".")[0].lower()}
    for key, value in machines.items():
        if not isinstance(value, dict):
            continue
        names = {key.lower()}
        host_val = str(value.get("hostname", "")).strip().lower()
        if host_val:
            names.add(host_val)
            names.add(host_val.split(".")[0])
        aliases = value.get("aliases")
        if isinstance(aliases, list):
            for alias in aliases:
                alias_str = str(alias).strip().lower()
                if alias_str:
                    names.add(alias_str)
        if candidates & names:
            return key, value
    return "", {}


def load_config(
    env: Mapping[str, str] | None = None,
    cwd: pathlib.Path | None = None,
    hostname: str | None = None,
    system_name: str | None = None,
) -> Config:
    base_env = dict(os.environ if env is None else env)
    work_dir = pathlib.Path.cwd() if cwd is None else pathlib.Path(cwd)
    config_dir = resolve_config_dir(base_env)

    dotenv_files = [
        config_dir / ".env",
        work_dir / ".env",
        work_dir / ".env.local",
    ]
    loaded_files: list[str] = []
    merged_env: dict[str, str] = {}
    for env_path in dotenv_files:
        parsed = _parse_dotenv(env_path)
        if parsed:
            loaded_files.append(str(env_path))
            merged_env.update(parsed)
    merged_env.update(base_env)

    config_dir = resolve_config_dir(merged_env)
    state_dir = resolve_state_dir(merged_env)

    sys_name = platform.system() if system_name is None else system_name
    is_mac = sys_name == "Darwin"
    local_host = (socket.gethostname() if hostname is None else hostname).strip() or "localhost"
    default_machine_name = local_host.split(".")[0] or "Computer"
    default_short_name = "Tene Mac" if is_mac else "Tene"

    explicit_cfg = merged_env.get("TENE_CONFIG", "").strip()
    config_candidates: list[pathlib.Path] = []
    if explicit_cfg:
        config_candidates.append(_expand_path(explicit_cfg))
    else:
        config_candidates.append(config_dir / "config.json")
        config_candidates.append(work_dir / "config.local.json")

    merged_cfg: dict[str, Any] = {}
    machines: dict[str, Any] = {}
    tailscale_cfg: dict[str, Any] = {}

    for cfg_path in config_candidates:
        data = _read_json_dict(cfg_path)
        if data:
            loaded_files.append(str(cfg_path))
            if isinstance(data.get("machines"), dict):
                machines.update(data["machines"])
            if isinstance(data.get("tailscale"), dict):
                tailscale_cfg.update(data["tailscale"])
            for k, v in data.items():
                if k not in ("machines", "tailscale"):
                    merged_cfg[k] = v

    for m_path in (config_dir / "machines.json", work_dir / "machines.local.json"):
        data = _read_json_dict(m_path)
        if data:
            loaded_files.append(str(m_path))
            machines.update(data)

    for t_path in (config_dir / "tailscale.json", work_dir / "tailscale.local.json"):
        data = _read_json_dict(t_path)
        if data:
            loaded_files.append(str(t_path))
            if isinstance(data.get("machines"), dict):
                existing = tailscale_cfg.get("machines")
                combined = dict(existing) if isinstance(existing, dict) else {}
                combined.update(data["machines"])
                tailscale_cfg["machines"] = combined
            for k, v in data.items():
                if k != "machines":
                    tailscale_cfg[k] = v

    preferred_id = (
        merged_env.get("TENE_MACHINE", "").strip()
        or str(merged_cfg.get("current_machine", "")).strip()
    )
    machine_id, machine_cfg = _match_machine(machines, preferred_id, local_host)

    effective: dict[str, Any] = dict(merged_cfg)
    effective.update({k: v for k, v in machine_cfg.items() if k != "tailscale"})

    effective_ts: dict[str, Any] = {k: v for k, v in tailscale_cfg.items() if k != "machines"}
    ts_machines = tailscale_cfg.get("machines")
    if isinstance(ts_machines, dict) and machine_id and isinstance(ts_machines.get(machine_id), dict):
        effective_ts.update(ts_machines[machine_id])
    if isinstance(machine_cfg.get("tailscale"), dict):
        effective_ts.update(machine_cfg["tailscale"])

    host = (
        merged_env.get("TENE_HOST")
        or merged_env.get("PHONE_DROP_HOST")
        or str(effective.get("host", "127.0.0.1"))
    ).strip() or "127.0.0.1"

    port = _parse_int(
        merged_env.get("TENE_PORT")
        or merged_env.get("PHONE_DROP_PORT")
        or effective.get("port"),
        8787,
    )

    drop_dir_raw = (
        merged_env.get("TENE_DIR")
        or merged_env.get("PHONE_DROP_DIR")
        or effective.get("drop_dir")
        or "~/Pictures/Tene"
    )
    drop_dir = _expand_path(drop_dir_raw)

    log_dir_raw = merged_env.get("TENE_LOG_DIR") or effective.get("log_dir") or state_dir
    log_dir = _expand_path(log_dir_raw)

    log_file_raw = merged_env.get("TENE_LOG_FILE") or effective.get("log_file")
    log_file = _expand_path(log_file_raw) if log_file_raw else log_dir / "server.log"

    history_file_raw = merged_env.get("TENE_HISTORY_FILE") or effective.get("history_file")
    history_file = _expand_path(history_file_raw) if history_file_raw else log_dir / "history.log"

    machine_name = (
        merged_env.get("TENE_MACHINE_NAME")
        or merged_env.get("PHONE_DROP_MACHINE_NAME")
        or str(effective.get("machine_name", "")).strip()
        or default_machine_name
    )

    short_name = (
        merged_env.get("TENE_NAME")
        or merged_env.get("PHONE_DROP_NAME")
        or str(effective.get("short_name", "")).strip()
        or default_short_name
    )

    tailscale_hostname = (
        merged_env.get("TENE_TAILSCALE_HOST")
        or str(effective_ts.get("hostname", "")).strip()
    )
    tailscale_https_port = _parse_int(
        merged_env.get("TENE_TAILSCALE_HTTPS_PORT") or effective_ts.get("https_port"),
        443,
    )
    tailscale_enabled = _parse_bool(
        merged_env.get("TENE_TAILSCALE_ENABLED"),
        _parse_bool(effective_ts.get("enabled"), bool(tailscale_hostname)),
    )

    max_upload_mb = max(
        1,
        _parse_int(
            merged_env.get("TENE_MAX_UPLOAD_MB") or effective.get("max_upload_mb"),
            50,
        ),
    )

    enable_clipboard = _parse_bool(
        merged_env.get("TENE_CLIPBOARD"),
        _parse_bool(effective.get("enable_clipboard"), True),
    )
    enable_notifications = _parse_bool(
        merged_env.get("TENE_NOTIFICATIONS"),
        _parse_bool(effective.get("enable_notifications"), True),
    )

    return Config(
        host=host,
        port=port,
        drop_dir=drop_dir,
        log_dir=log_dir,
        log_file=log_file,
        history_file=history_file,
        machine_id=machine_id,
        machine_name=machine_name,
        short_name=short_name,
        tailscale_enabled=tailscale_enabled,
        tailscale_https_port=tailscale_https_port,
        tailscale_hostname=tailscale_hostname,
        max_upload_mb=max_upload_mb,
        enable_clipboard=enable_clipboard,
        enable_notifications=enable_notifications,
        config_dir=config_dir,
        loaded_files=tuple(loaded_files),
    )
