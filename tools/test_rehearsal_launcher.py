from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from tools.rehearsal_launcher import ensure_tls


class RehearsalTests(unittest.TestCase):
    def test_reuse_and_ca_rotation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            public = root / "public.cer"
            server = root / "server.pem"
            def prepare():
                ensure_tls("192.168.1.22", root, public)
                cert = x509.load_pem_x509_certificate(server.read_bytes())
                ca = x509.load_der_x509_certificate(public.read_bytes())
                cert.verify_directly_issued_by(ca)
                self.assertEqual(ca.public_bytes(Encoding.PEM), (root / "ca.pem").read_bytes())
                return cert
            first = prepare()
            public.write_bytes(b"stale")
            self.assertEqual(first, prepare())
            (root / "ca-key.pem").unlink()
            self.assertNotEqual(first, prepare())

    def test_launcher_prints_public_instructions_without_join_secrets(self):
        import subprocess
        import sys
        code = """
from pathlib import Path
import tempfile
from unittest.mock import patch
import tools.rehearsal_launcher as r
with tempfile.TemporaryDirectory() as tmp:
    r.TLS_DIR = Path(tmp)
    r.PUBLIC_CA = Path(tmp) / "public.cer"
    with patch.dict(r.os.environ, {"VAELTHAR_FREE_TIER": ""}), patch.object(r, 'load_gemini_key', return_value='fake-key'), patch('uvicorn.Server.run') as run:
        try:
            r.serve()
        except SystemExit as exc:
            assert 'BLOCKED' in str(exc)
        else:
            raise AssertionError("Unconfirmed account allowed")
        run.assert_not_called()
        r.os.environ["VAELTHAR_FREE_TIER"] = "gemini"
        r.serve()
        run.assert_called_once()
        assert len(list(Path(tmp).glob('events-*.jsonl'))) == 1
"""
        output = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1])
        self.assertIn(b"PC ve 2. cihaz: https://", output)
        self.assertIn(b"public.cer", output)
        self.assertNotIn(b"fake-key", output)
        self.assertNotIn(b"Onur:", output)
