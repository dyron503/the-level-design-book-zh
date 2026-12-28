import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from book.__main__ import (SUMMARY, check_images, draft, finish, rebase, start,
                           status)
from book.media import LEGACY, MANIFEST, fingerprint, images, localize, verify
from book.sync import (BASE, CACHE, INDEX, DownloadError, load, normalize, read, save, snapshot,
                       sha, sync, write)


class BookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = os.getcwd()
        os.chdir(tmp.name)
        self.addCleanup(os.chdir, old)
        self.enterContext(redirect_stdout(io.StringIO()))
        save(INDEX, {"P0001": {"slug": "master", "zh": "README.md"}})
        write(SUMMARY, "* [首页](README.md)\n")
        write(Path("README.md"), "# 首页\n")
        self.source = "# Home\n\nFirst\n"
        self.index = "- [Home](" + BASE + "master.md)\n"
        self.enterContext(patch("book.sync.download", self.get))
        sync()

    def get(self, url):
        return (self.index if url.endswith(".txt") else self.source).encode()

    def test_review_pinned_across_updates(self):
        pages = load(INDEX)
        rev = pages["P0001"]["latest"]
        start("P0001", pages)
        path = draft("P0001")/"zh.md"
        self.assertTrue(read(path).startswith("# 首页"))
        write(path, "# 首页\n\n译文\n")
        for word in ("Second", "Third"):
            self.source = "# Home\n\n" + word
            sync()
        pages = load(INDEX)
        start("P0001", pages)
        finish("P0001", pages, rev, False)
        self.assertEqual(read(Path("README.md")), "# 首页\n")
        finish("P0001", pages, rev, True)
        self.assertIn("译文", read(Path("README.md")))
        self.assertEqual(status("P0001", pages["P0001"]), "待更新")
        self.assertIn("First", read(snapshot("P0001", rev)))

    def test_conflict(self):
        pages = load(INDEX)
        start("P0001", pages)
        write(Path("README.md"), "# 外部修改\n")
        with self.assertRaises(ValueError):
            finish("P0001", pages, pages["P0001"]["latest"], True)

    def test_tls_failure_keeps_draft_and_retry_preserves_edits(self):
        host = "https://1666186240-files.gitbook.io/"
        self.source = f"# Home\n\n![one]({host}a.png)\n![two]({host}b.png?alt=media&token=private)"
        sync()
        pages = load(INDEX)
        rev = pages["P0001"]["latest"]
        buf = io.BytesIO()
        Image.new("RGB", (10, 10), "blue").save(buf, "PNG")
        with patch("book.media.download", side_effect=[buf.getvalue(), DownloadError("curl 35")]):
            start("P0001", pages)
        path = draft("P0001")/"zh.md"
        self.assertIn("book-pending:", read(path))
        self.assertNotIn("private", read(path))
        write(path, read(path) + "\n我的译文\n")
        with self.assertRaisesRegex(ValueError, "待补图片"):
            finish("P0001", pages, rev, True)
        with patch("book.media.download", return_value=buf.getvalue()) as fetch:
            start("P0001", pages)
            self.assertEqual(fetch.call_count, 1)
        self.assertIn("我的译文", read(path))
        for name in ("en.md", "zh.md"):
            text = read(path.parent/name)
            self.assertNotIn("book-pending:", text)
            self.assertEqual(text.count(".gitbook/assets/"), 2)
        finish("P0001", pages, rev, True)

    def test_index_and_failure(self):
        before = read(INDEX)
        sync()
        self.assertEqual(before, read(INDEX))
        self.source = "<html>error</html>"
        with self.assertRaises(ValueError):
            sync()
        self.assertEqual(before, read(INDEX))
        self.source = "# New\n\nText"
        self.index += "- [New](" + BASE + "new.md)\n"
        sync()
        pages = load(INDEX)
        start("P0002", pages)
        finish("P0002", pages, pages["P0002"]["latest"], True)
        self.assertIn("[New](new.md)", read(SUMMARY))

    def test_media(self):
        url = "https://1666186240-files.gitbook.io/a.png?alt=media"
        raw = f'# Test\n![one]({url}\\&token=abc)\n<img src="{url}&amp;token=def">'
        self.assertEqual(len(images(raw)), 1)
        self.assertNotIn("token", normalize(raw))
        buf = io.BytesIO()
        Image.new("RGBA", (200, 200), (12, 13, 14, 100)).save(buf, "PNG")
        with patch("book.media.original", return_value=buf.getvalue()):
            text = localize("P0001", raw, normalize(raw), {})
            self.assertEqual(verify("P0001", raw, False), {})
            localize("P0002", raw, normalize(raw), {})
        self.assertEqual(text.count("p0001-f001"), 2)
        self.assertEqual(len(list(Path(".gitbook/assets").iterdir())), 1)
        other = io.BytesIO()
        Image.new("RGB", (200, 200), "red").save(other, "PNG")
        with patch("book.media.original", return_value=other.getvalue()):
            self.assertIn(url, verify("P0001", raw, False))
        self.assertNotIn("token", read(MANIFEST))

    def test_reorder_move_and_removal(self):
        self.index += "- [A](" + BASE + "a.md)\n- [B](" + BASE + "b.md)\n"
        sync()
        self.index = "\n".join(reversed(self.index.splitlines()))
        sync()
        self.assertEqual(load(INDEX)["P0002"]["order"], 2)
        self.assertEqual(load(INDEX)["P0003"]["order"], 1)
        self.index = self.index.replace("/a.md", "/c.md")
        with self.assertRaises(ValueError):
            sync()
        sync(accept=True)
        pages = load(INDEX)
        self.assertTrue(pages["P0002"]["missing"])
        self.assertEqual(pages["P0004"]["slug"], "c")

    def test_legacy_paths(self):
        path = Path(".gitbook/assets/image (1).png")
        write(path, b"test")
        text = f'<img src="../{path.as_posix()}">'
        temp = rebase(text, Path("process"), CACHE)
        check_images(temp, CACHE)
        self.assertEqual(rebase(temp, CACHE, Path("process")), text)

    def test_reuse_migrated_image_and_reserve_number(self):
        buf = io.BytesIO()
        Image.new("RGB", (10, 10), "blue").save(buf, "PNG")
        blue = buf.getvalue()
        path = Path(".gitbook/assets/p0001-f004-old.png")
        write(path, blue)
        save(LEGACY, {sha(blue): dict(slots=["p0001-f004"], pixels=fingerprint(blue),
                                      output=sha(blue), path=path.as_posix())})
        buf = io.BytesIO()
        Image.new("RGB", (10, 10), "red").save(buf, "PNG")
        text = "![red](https://example.org/red.png)\n![blue](https://example.org/blue.png)"
        with patch("book.media.original", side_effect=[buf.getvalue(), blue]):
            result = localize("P0001", text, text, {})
        self.assertIn("p0001-f005-", result)
        self.assertIn(path.as_posix(), result)
