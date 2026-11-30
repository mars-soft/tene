from __future__ import annotations

import json
import pathlib
import re
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from tene import __build__, __commit__, __version__
from tene.config import Config, load_config
from tene.server import TeneHTTPServer, _is_allowed_origin

ROOT = pathlib.Path(__file__).resolve().parent.parent

TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff"
    b"\xff?\x00\x05\xfe\x02\xfeA\x89\x19\x95\x00\x00\x00\x00IEND\xaeB`\x82"
)


class ConfigTest(unittest.TestCase):
    def test_loads_single_local_config_across_os(self) -> None:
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

            win_appdata = root / "AppData" / "tene"
            win_appdata.mkdir(parents=True)
            (win_appdata / "config.json").write_text(
                json.dumps({"machine_name": "Win Box", "short_name": "Tene Win", "port": 8899}),
                encoding="utf-8",
            )
            win_cfg = load_config(
                env={"APPDATA": str(root / "AppData"), "LOCALAPPDATA": str(root / "LocalAppData")},
                cwd=root,
                hostname="win-pc",
                system_name="Windows",
            )
            self.assertEqual(win_cfg.machine_name, "Win Box")
            self.assertEqual(win_cfg.port, 8899)
            self.assertEqual(win_cfg.log_file, root / "LocalAppData" / "tene" / "server.log")

            mac_cfg = load_config(env={}, cwd=root, hostname="mac-air", system_name="Darwin")
            self.assertEqual(mac_cfg.short_name, "Tene")

    def test_origin_check(self) -> None:
        cfg = load_config(env={"TENE_TAILSCALE_HOST": "box.example.ts.net"}, cwd=ROOT)
        self.assertTrue(_is_allowed_origin("", "127.0.0.1:8787", cfg))
        self.assertTrue(_is_allowed_origin("http://127.0.0.1:8787", "127.0.0.1:8787", cfg))
        self.assertTrue(_is_allowed_origin("https://box.example.ts.net", "box.example.ts.net", cfg))
        self.assertFalse(_is_allowed_origin("https://evil.example.com", "127.0.0.1:8787", cfg))
        self.assertFalse(_is_allowed_origin("http://evil.example:8787", "evil.example:8787", cfg))
        self.assertFalse(_is_allowed_origin("null", "127.0.0.1:8787", cfg))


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

    def _get(self, path: str, extra_headers: dict[str, str] | None = None) -> tuple[int, str, bytes]:
        req = urllib.request.Request(f"{self.base_url}{path}", headers=extra_headers or {}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as err:
            try:
                return err.code, err.headers.get("Content-Type", ""), err.read()
            finally:
                err.close()

    def _post(
        self,
        path: str,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, bytes]:
        headers = {"Content-Type": content_type}
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(f"{self.base_url}{path}", data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            try:
                return err.code, err.read()
            finally:
                err.close()

    def test_pwa_brand_routes_security_and_drops(self) -> None:
        code, ct, html_body = self._get("/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", ct)
        self.assertIn(b"Tene Test", html_body)
        self.assertIn(b"/mars-mark.webp", html_body)
        self.assertIn(b"/apple-touch-icon.png", html_body)

        for icon_path in ("/icon-192.png", "/icon-512.png", "/apple-touch-icon.png"):
            code, ct, png = self._get(icon_path)
            self.assertEqual(code, 200)
            self.assertEqual(ct, "image/png")
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))

        code, _, manifest_raw = self._get("/manifest.json")
        self.assertEqual(code, 200)
        manifest = json.loads(manifest_raw.decode("utf-8"))
        self.assertEqual(manifest["short_name"], "Tene Test")
        self.assertTrue(all(ic["purpose"] in ("any", "maskable") for ic in manifest["icons"]))

        code, _, health_raw = self._get("/healthz")
        self.assertEqual(code, 200)
        health = json.loads(health_raw.decode("utf-8"))
        self.assertEqual(health["version"], __version__)
        self.assertEqual(health["commit"], __commit__)
        self.assertEqual(health["build"], __build__)
        self.assertTrue(__commit__)
        self.assertIn(__build__.encode("utf-8"), html_body)

        code, _, peers_raw = self._get("/peers")
        self.assertEqual(code, 200)
        peers_payload = json.loads(peers_raw.decode("utf-8"))
        self.assertTrue(peers_payload["ok"])
        self.assertEqual(len(peers_payload["machines"]), 1)
        self.assertTrue(peers_payload["machines"][0]["online"])

        code, _ = self._post(
            "/drop",
            b"evil payload",
            "text/plain",
            extra_headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(code, 403)

        code, resp_raw = self._post("/drop", b"hello from phone", "text/plain; charset=utf-8")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(resp_raw.decode("utf-8"))["kind"], "text")
        self.assertEqual((self.config.drop_dir / "latest.txt").read_text(encoding="utf-8"), "hello from phone")

        boundary = "----TeneBoundaryTest"
        pdf_bytes = b"%PDF-1.7\x00\x01\x02binary"
        multipart_pdf = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="doc.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
        ).encode("utf-8") + pdf_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
        code, resp_raw = self._post("/drop", multipart_pdf, f"multipart/form-data; boundary={boundary}")
        self.assertEqual(code, 200)
        resp = json.loads(resp_raw.decode("utf-8"))
        self.assertEqual(resp["kind"], "file")
        self.assertEqual(pathlib.Path(resp["saved"][0]).read_bytes(), pdf_bytes)
        self.assertEqual((self.config.drop_dir / "latest.txt").read_text(encoding="utf-8"), "hello from phone")

        multipart_png = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="shot.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode("utf-8") + TINY_PNG + f"\r\n--{boundary}--\r\n".encode("utf-8")
        code, _ = self._post("/drop", multipart_png, f"multipart/form-data; boundary={boundary}")
        self.assertEqual(code, 200)
        self.assertEqual((self.config.drop_dir / "latest.png").read_bytes(), TINY_PNG)

        code, share_html = self._post("/drop?share_target=1", b"shared url", "text/plain")
        self.assertEqual(code, 200)
        self.assertIn(b"Sent text to Test Workstation clipboard!", share_html)

        code, _ = self._post("/drop", b"", "text/plain")
        self.assertEqual(code, 400)

        code, _, _ = self._get("/clipboard", extra_headers={"Origin": "https://evil.example.com"})
        self.assertEqual(code, 403)
        code, _, _ = self._get("/clipboard", extra_headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(code, 403)

        code, ct, clip_raw = self._get("/clipboard")
        self.assertEqual(code, 200)
        self.assertIn("application/json", ct)
        clip = json.loads(clip_raw.decode("utf-8"))
        self.assertTrue(clip["ok"])
        self.assertEqual(clip["kind"], "text")
        self.assertEqual(clip["text"], "shared url")

        (self.config.drop_dir / "latest.txt").unlink()
        code, ct, clip_img = self._get("/clipboard")
        self.assertEqual(code, 200)
        self.assertEqual(ct, "image/png")
        self.assertEqual(clip_img, TINY_PNG)

        (self.config.drop_dir / "latest.png").unlink()
        code, _, clip_empty = self._get("/clipboard")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(clip_empty.decode("utf-8"))["kind"], "empty")

    def test_auto_drop_preserves_desktop_clipboard_for_pull(self) -> None:
        self.config.drop_dir.mkdir(parents=True, exist_ok=True)
        (self.config.drop_dir / "latest.txt").write_text("from desktop", encoding="utf-8")

        code, _ = self._post("/drop?auto=1", b"from phone", "text/plain; charset=utf-8")
        self.assertEqual(code, 200)
        self.assertEqual((self.config.drop_dir / "latest.txt").read_text(encoding="utf-8"), "from phone")

        code, _, raw = self._get("/clipboard")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw.decode("utf-8"))["text"], "from desktop")

        code, _ = self._post("/drop?auto=1", b"from phone 2", "text/plain; charset=utf-8")
        self.assertEqual(code, 200)
        self.assertEqual((self.config.drop_dir / "latest.txt").read_text(encoding="utf-8"), "from phone 2")
        code, _, raw = self._get("/clipboard")
        self.assertEqual(json.loads(raw.decode("utf-8"))["text"], "from desktop")

        (self.config.drop_dir / "latest.txt").write_text("fresh desktop", encoding="utf-8")
        code, _, raw = self._get("/clipboard")
        self.assertEqual(json.loads(raw.decode("utf-8"))["text"], "fresh desktop")

        code, _ = self._post("/drop?auto=1", b"from phone 3", "text/plain; charset=utf-8")
        self.assertEqual(code, 200)
        code, _ = self._post("/drop", b"manual phone", "text/plain; charset=utf-8")
        self.assertEqual(code, 200)
        code, _, raw = self._get("/clipboard")
        self.assertEqual(json.loads(raw.decode("utf-8"))["text"], "manual phone")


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
            if not path.is_file() or path.suffix.lower() in (".webp", ".png", ".jpg", ".gif"):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for pat in patterns:
                self.assertIsNone(pat.search(text), f"Matched {pat.pattern} in {rel}")


if __name__ == "__main__":
    unittest.main()
