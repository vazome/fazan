from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import os
from pathlib import Path
import tempfile
import threading
import unittest

from fazan import _http, stored
from fazan._lock import lock


class FileLocks(unittest.TestCase):
    def test_content_is_readable_while_locked_and_waiters_can_take_over(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            file = Path(tmp) / "times"
            file.write_bytes(b"one")
            arriving, entered = threading.Event(), threading.Event()

            def read_locked() -> bytes:
                with file.open("rb+") as reader:
                    arriving.set()
                    lock(reader.fileno(), shared=True)
                    entered.set()
                    return reader.read()

            with file.open("rb+") as writer:
                writer.seek(1)
                lock(writer.fileno())
                self.assertEqual(writer.tell(), 1)
                with file.open("rb+") as reader:
                    self.assertEqual(reader.read(), b"one")
                    with self.assertRaises(BlockingIOError):
                        lock(reader.fileno(), wait=False)
                result = pool.submit(read_locked)
                self.assertTrue(arriving.wait(5))
                self.assertFalse(entered.wait(.1))
                writer.seek(0)
                writer.truncate()
                writer.write(b"two")
            self.assertEqual(result.result(timeout=5), b"two")
            self.assertEqual(file.stat().st_size, 3)

    def test_manifest_lock_stays_out_of_the_records_and_cannot_be_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            sources = Path(tmp) / "sources"
            args = dict(kind="data", source_url="https://example.org/", retrieved_at="2026-01-01T00:00:00Z")
            _http.write_artifact(sources, "facts.md", "café", **args)
            records = stored.load_manifest(sources)
            self.assertEqual(list(records), ["facts.md"])
            self.assertEqual(records["facts.md"]["path"], "sources/facts.md")
            latch = sources / _http.MANIFEST_LOCK
            self.assertEqual(latch.is_file(), os.name == "nt")
            with self.assertRaisesRegex(stored.Problem, "internal lock"):
                stored.read_source(latch)
            with self.assertRaisesRegex(ValueError, "internal lock"):
                _http.write_artifact(sources, latch.name, "this is not evidence", **args)

    def test_a_source_with_windows_line_endings_keeps_its_body_and_byte_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            raw = b"# Download\r\n\r\n---\r\n\r\nOne line\r\nTwo lines\r\n"
            args = dict(kind="data", source_url="https://example.org/", retrieved_at="2026-01-01T00:00:00Z")
            receipt = _http.write_artifact(tmp, "facts.md", raw, **args)
            body, record = stored.read_source(Path(tmp) / "facts.md")
            self.assertEqual(body, "\nOne line\nTwo lines\n")
            self.assertEqual(record["sha256"], receipt["sha256"])
            self.assertEqual((Path(tmp) / "facts.md").read_bytes(), raw)

    @unittest.skipUnless(os.name == "nt", "checks reserved Windows file names")
    def test_reserved_names_can_be_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("con.md", "NUL", "LPT2.csv", "COM9"):
                (Path(tmp) / _http.safe_filename(name)).write_bytes(b"")
