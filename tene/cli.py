from __future__ import annotations

import argparse
import json
import pathlib
import sys

from . import __version__
from .config import Config, load_config
from .server import run_server
from .service import init_local_config, install_service, setup_tailscale


def _status_payload(config: Config) -> dict[str, object]:
    url = ""
    if config.tailscale_hostname:
        suffix = "" if config.tailscale_https_port == 443 else f":{config.tailscale_https_port}"
        url = f"https://{config.tailscale_hostname}{suffix}"
    return {
        "app": "tene",
        "version": __version__,
        "machine_id": config.machine_id,
        "machine_name": config.machine_name,
        "short_name": config.short_name,
        "listen": f"http://{config.host}:{config.port}",
        "drop_dir": str(config.drop_dir),
        "log_file": str(config.log_file),
        "history_file": str(config.history_file),
        "config_dir": str(config.config_dir),
        "loaded_files": list(config.loaded_files),
        "tailscale": {
            "enabled": config.tailscale_enabled,
            "hostname": config.tailscale_hostname,
            "https_port": config.tailscale_https_port,
            "url": url,
        },
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tene")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("serve")

    init_p = sub.add_parser("init")
    init_p.add_argument("--machine-key")
    init_p.add_argument("--machine-name")
    init_p.add_argument("--short-name")
    init_p.add_argument("--port", type=int)
    init_p.add_argument("--drop-dir")
    init_p.add_argument("--tailscale-https-port", type=int)
    init_p.add_argument("--tailscale-hostname")
    init_p.add_argument("--force", action="store_true")

    sub.add_parser("status")

    svc_p = sub.add_parser("install-service")
    svc_p.add_argument("--executable", default=str(pathlib.Path(sys.argv[0]).resolve()))
    svc_p.add_argument("--dry-run", action="store_true")

    ts_p = sub.add_parser("setup-tailscale")
    ts_p.add_argument("--dry-run", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    config = load_config()
    cmd = args.command or "serve"

    if cmd == "serve":
        run_server(config)
        return 0

    if cmd == "init":
        written = init_local_config(
            config,
            machine_key=args.machine_key,
            machine_name=args.machine_name,
            short_name=args.short_name,
            port=args.port,
            drop_dir=args.drop_dir,
            tailscale_https_port=args.tailscale_https_port,
            tailscale_hostname=args.tailscale_hostname,
            force=args.force,
        )
        print(json.dumps({k: str(v) for k, v in written.items()}, indent=2))
        return 0

    if cmd == "status":
        print(json.dumps(_status_payload(config), indent=2))
        return 0

    if cmd == "install-service":
        path = install_service(config, args.executable, dry_run=args.dry_run)
        print(str(path))
        return 0

    if cmd == "setup-tailscale":
        cmd_list = setup_tailscale(config, dry_run=args.dry_run)
        print(" ".join(cmd_list))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
