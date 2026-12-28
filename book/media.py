import html
import io
import re
from pathlib import Path
from urllib.parse import urlsplit

from .sync import ASSETS, CACHE, DATA, TOKEN, DownloadError, download, load, save, sha, write

MANIFEST = DATA / "assets.json"
LEGACY = DATA / "legacy-assets.json"
IMAGE = re.compile(
    r"""(?:!\[(?:\\.|[^\]\n])*\]\(<?|<img\b[^>]*?\bsrc=["']|^cover:\s*"""
    r"""|href="(?=https://1666186240-files\.gitbook\.io/[^"]+\.(?:png|jpe?g|webp|gif)\?))"""
    r"""(https://(?:[^\s"'()<>]|\([^()\s]*\))+)""", re.M | re.I)
HOSTS = {"1666186240-files.gitbook.io", "mclogeblog.files.wordpress.com",
         "1.bp.blogspot.com", "3.bp.blogspot.com"}


def images(raw):
    return {TOKEN.sub("", m[1]): html.unescape(m[1].replace(r"\&", "&"))
            for m in IMAGE.finditer(raw)}


def original(url, refresh=False):
    path = CACHE / "originals" / sha(TOKEN.sub("", url))
    if refresh or not path.exists():
        if urlsplit(url).hostname not in HOSTS:
            raise ValueError("未配置图片来源 " + str(urlsplit(url).hostname))
        data = download(url)
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        write(path, data)
    return path.read_bytes()


def fingerprint(data):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as im:
        if getattr(im, "is_animated", False):
            return sha(data)
        pixels = ImageOps.exif_transpose(im).convert("RGBA")
        return sha(f"{pixels.size}:" + sha(pixels.tobytes()))


def verify(pid, raw, offline):
    tracked = load(MANIFEST).get(pid, {})
    urls = images(raw)
    changes = {}
    for key, entry in tracked.items():
        if key in urls:
            digest = fingerprint(original(urls[key], not offline))
            if digest != entry["initial"]:
                changes[key] = digest
    return changes


def optimize(data, keep=False):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as im:
        ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif"}.get(im.format)
        if not ext:
            raise ValueError("未知图片格式")
        if keep or getattr(im, "is_animated", False) or ext in ("webp", "gif"):
            return data, ext
        fixed = ImageOps.exif_transpose(im)
        buf = io.BytesIO()
        fixed.save(buf, "WEBP", lossless=ext == "png", quality=85,
                   icc_profile=im.info.get("icc_profile", b""))
        if buf.tell() < len(data):
            with Image.open(buf) as check:
                check.load()
                if check.size == fixed.size:
                    return buf.getvalue(), "webp"
        return data, ext


def localize(pid, raw, source, expected, keep=False, pending=None):
    manifest = load(MANIFEST)
    records = manifest.setdefault(pid, {})
    migrated = load(LEGACY)
    prefix = pid.lower() + "-f"
    reserved = {int(slot[len(prefix):]): entry for entry in migrated.values()
                for slot in entry["slots"] if slot.startswith(prefix)}
    used = {record["number"] for record in records.values()}
    by_pixels = {entry["pixels"]: entry for entry in migrated.values()}
    existing = {sha(f.read_bytes()): f for f in sorted(ASSETS.glob("*")) if f.is_file()}
    urls = images(raw)
    for index, (key, url) in enumerate(urls.items(), 1):
        previous = records.get(key)
        if previous and not keep:
            cached = Path(previous["path"])
            if (previous["pixels"] == expected.get(key, previous["initial"])
                    and cached.exists() and sha(cached.read_bytes()) == previous["output"]):
                continue
        try:
            data = original(url)
        except DownloadError as error:
            if pending is None:
                raise
            pending[key] = "book-pending:" + sha(key)
            print(f"{pid} 第 {index}/{len(urls)} 张图 {urlsplit(url).hostname} {error}，稍后补图")
            continue
        digest = fingerprint(data)
        if previous is None:
            number = next((n for n, old in sorted(reserved.items())
                           if n not in used and old["pixels"] == digest),
                          max({0, *reserved, *used}) + 1)
            used.add(number)
            records[key] = {"number": number, "initial": digest}
        item = records[key]
        if digest != expected.get(key, item["initial"]):
            raise ValueError("图片版本已变化，请先 sync")
        match = by_pixels.get(digest)
        if not keep and match and match["output"] in existing:
            migrated_path = existing[match["output"]]
            output, ext = migrated_path.read_bytes(), migrated_path.suffix[1:]
        else:
            output, ext = optimize(data, keep)
        hashed = sha(output)
        dest = existing.get(hashed)
        if not dest:
            dest = ASSETS / f"{pid.lower()}-f{item['number']:03}-{hashed[:12]}.{ext}"
            write(dest, output)
            existing[hashed] = dest
        item.update(original=sha(data), pixels=digest, output=hashed, path=dest.as_posix(),
                    before=len(data), after=len(output))
        print(pid, item["number"], len(data), "->", len(output))
    save(MANIFEST, manifest)
    def replace(m):
        if pending and m[1] in pending:
            return m[0][:m.start(1)-m.start()] + pending[m[1]]
        path = records[m[1]]["path"].replace(" ", "%20").replace("(", "%28").replace(")", "%29")
        return m[0][:m.start(1)-m.start()] + "/" + path
    return IMAGE.sub(replace, source)
