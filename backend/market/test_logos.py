"""GET /api/logos/{market}/{symbol}. 로그인 없이 부른다."""
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings


class LogoTests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "logos" / "us").mkdir(parents=True)
        (root / "logos" / "us" / "BRK.B.webp").write_bytes(b"logo")
        (root / "logos" / "cut" / "us").mkdir(parents=True)
        (root / "logos" / "cut" / "us" / "BRK.B.webp").write_bytes(b"cut")
        (root / "secret.webp").write_bytes(b"secret")
        settings = override_settings(LOGO_DIR=root / "logos")
        settings.enable()
        self.addCleanup(settings.disable)

    def test_serves_file_and_caches(self):
        r = self.client.get("/api/logos/us/brk.b")
        assert (r.status_code, r.content, r["Content-Type"]) == (200, b"logo", "image/webp")
        assert "max-age" in r["Cache-Control"] and not r.has_header("Vary")

    def test_cut_serves_transparent_logo(self):
        assert self.client.get("/api/logos/us/BRK.B?cut=1").content == b"cut"
        assert self.client.get("/api/logos/us/NONE?cut=1").status_code == 404

    def test_missing_logo_is_404(self):
        assert self.client.get("/api/logos/us/NONE").status_code == 404
        assert self.client.get("/api/logos/jp/BRK.B").status_code == 404

    def test_cannot_leave_logo_folder(self):
        for symbol in ("..%5Csecret", "..%2Fsecret", "%2E%2E%2F%2E%2E%2Fsecret"):
            assert self.client.get(f"/api/logos/us/{symbol}").status_code == 404
        assert self.client.get("/api/logos/../secret").status_code == 404
