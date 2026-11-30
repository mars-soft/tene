from __future__ import annotations

import json
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tene import __version__
from tene.config import Config, load_config
from tene.server import TeneHTTPServer

TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff"
    b"\xff?\x00\x05\xfe\x02\xfeA\x89\x19\x95\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ConfigTest(unittest.TestCase):
    def test_loads_single_local_config_and_matches_machine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            cfg_dir = root / "xdg" / "tene"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "config.json").write_text(
                json.dumps(
                    {
                        "host": "127.0.0.1",
                        "port": 8787,
                        "drop_dir": str(root / "drops"),
                        "log_file": str(root / "logs" / "server.log"),
                        "machines": {
                            "desktop": {
                                "hostname": "alpha-box",
                                "machine_name": "Alpha Desktop",
                                "short_name": "Tene Alpha",
                                "port": 9123,
                                "tailscale_hostname": "alpha-box.example.ts.net",
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )

            cfg = load_config(
                env={"XDG_CONFIG_HOME": str(root / "xdg")},
                cwd=root,
                hostname="alpha-box.local",
                system_name="Linux",
            )
            self.assertEqual(cfg.machine_name, "Alpha Desktop")
            self.assertEqual(cfg.short_name, "Tene Alpha")
            self.assertEqual(cfg.port, 9123)
            self.assertEqual(cfg.tailscale_hostname, "alpha-box.example.ts.net")

            env_override = load_config(
                env={"XDG_CONFIG_HOME": str(root / "xdg"), "TENE_PORT": "9200", "TENE_NAME": "Override"},
                cwd=root,
                hostname="alpha-box",
                system_name="Linux",
            )
            self.assertEqual(env_override.port, 9200)
            self.assertEqual(env_override.short_name, "Override")


class LiveServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self._tmp.name)
        self.config = Config(
            host="127.0.0.1",
            port=0,
            drop_dir=root / "drops",
            log_file=root / "logs" / "server.log",
            history_file=root / "logs" / "history.log",
            machine_name="Test Workstation",
            short_name="Tene Test",
            tailscale_hostname="",
            enable_clipboard=False,
            enable_notifications=False,
            config_file="",
        )
        self.server = TeneHTTPServer(self.config)
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self._tmp.cleanup()

    def _get(self, path: str) -> tuple[int, str, bytes]:
        with urllib.request.urlopen(f"{self.base_url}{path}", timeout=5) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()

    def _post(self, path: str, body: bytes, content_type: str, follow_redirect: bool = True) -> tuple[int, str, bytes]:
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        opener = urllib.request.build_opener() if follow_redirect else urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.status, resp.headers.get("Location", ""), resp.read()
        except urllib.error.HTTPError as err:
            try:
                return err.code, err.headers.get("Location", ""), err.read()
            finally:
                err.close()

    def test_pwa_routes_icons_and_drops(self) -> None:
        code, ct, html_body = self._get("/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", ct)
        self.assertIn(b"Tene Test", html_body)
        self.assertIn(b'id="updateBtn"', html_body)
        self.assertIn(b'id="installBtn"', html_body)

        code, _, manifest_raw = self._get("/manifest.json")
        self.assertEqual(code, 200)
        manifest = json.loads(manifest_raw.decode("utf-8"))
        self.assertEqual(manifest["id"], "/")
        self.assertEqual(manifest["short_name"], "Tene Test")
        self.assertEqual(manifest["share_target"]["action"], "/drop?share_target=1")

        for icon_path, expected_size in (("/icon-192.png", 192), ("/icon-512.png", 512)):
            code, ct, png = self._get(icon_path)
            self.assertEqual(code, 200)
            self.assertEqual(ct, "image/png")
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(struct.unpack(">II", png[16:24]), (expected_size, expected_size))

        head_req = urllib.request.Request(f"{self.base_url}/icon-192.png", method="HEAD")
        with urllib.request.urlopen(head_req, timeout=5) as head_resp:
            self.assertEqual(head_resp.status, 200)
            self.assertEqual(head_resp.headers.get("Content-Type"), "image/png")
            self.assertEqual(head_resp.read(), b"")

        code, _, health_raw = self._get("/healthz")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(health_raw.decode("utf-8"))["version"], __version__)

        code, _, resp_raw = self._post("/drop", b"hello from phone", "text/plain; charset=utf-8")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(resp_raw.decode("utf-8"))["kind"], "text")
        self.assertEqual((self.config.drop_dir / "latest.txt").read_text(encoding="utf-8"), "hello from phone")

        boundary = "----TeneBoundaryTest"
        multipart = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="shot.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode("utf-8") + TINY_PNG + f"\r\n--{boundary}--\r\n".encode("utf-8")
        code, _, _ = self._post("/drop", multipart, f"multipart/form-data; boundary={boundary}")
        self.assertEqual(code, 200)
        self.assertEqual((self.config.drop_dir / "latest.png").read_bytes(), TINY_PNG)

        code, loc, _ = self._post("/drop?share_target=1", b"shared url", "text/plain", follow_redirect=False)
        self.assertEqual(code, 303)
        self.assertEqual(loc, "/?shared=1&kind=text")
        code, _, shared_html = self._get(loc)
        self.assertEqual(code, 200)
        self.assertIn(b"Sent text to Test Workstation clipboard!", shared_html)

        code, _, _ = self._post("/drop", b"", "text/plain")
        self.assertEqual(code, 400)


class PublicRepoHygieneTest(unittest.TestCase):
    def test_tracked_files_contain_no_personal_paths_or_tailnet_ids(self) -> None:
        proc = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            text=True,
            check=True,
        )
        files = [line for line in proc.stdout.splitlines() if line.strip()]
        self.assertTrue(files)
        patterns = [
            re.compile(r"/home/[a-zA-Z0-9._-]+"),
            re.compile(r"/Users/[a-zA-Z0-9._-]+"),
            re.compile(r"\.tail[0-9a-f]{4,}\.ts\.net"),
            re.compile(r"\b100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+\b"),
        ]
        for rel in files:
            path = ROOT / rel
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for pat in patterns:
                self.assertIsNone(pat.search(text), f"Matched {pat.pattern} in {rel}")


if __name__ == "__main__":
    unittest.main()
