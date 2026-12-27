import hashlib
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

BASE = "https://book.leveldesignbook.com/"
DATA = Path("translation")
CACHE = Path(".cache/book")
INDEX = DATA / "pages.json"
ASSETS = Path(".gitbook/assets")
TOKEN = re.compile(r"(?:\\?&(?:amp;)?|\?)token=[\w.-]+", re.I)


def read(path):
    return path.read_text(encoding="utf-8")


def load(path):
    return json.loads(read(path)) if path.exists() else {}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if isinstance(data, bytes):
        tmp.write_bytes(data)
    else:
        tmp.write_text(data, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def save(path, data):
    write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


class DownloadError(ValueError):
    pass


def download(url):
    # Keep signed URLs out of logs and the process command line.
    if not url.startswith("https://") or any(c in url for c in '"\\\r\n'):
        raise ValueError("无效 HTTPS 地址")
    env = os.environ.copy()
    # curl reads proxy environment variables but does not use Windows proxy settings.
    if os.name == "nt" and not any(env.get(key) for key in ("HTTPS_PROXY", "ALL_PROXY")):
        host = urlsplit(url).hostname
        proxy = getproxies().get("https")
        if proxy and not proxy_bypass(host):
            env["HTTPS_PROXY"] = proxy
    result = subprocess.run(
        ["curl", "-q", "-fsL", "--proto", "=https", "--retry", "3", "--retry-all-errors",
         "--max-time", "40", "--max-filesize", "52428800", "-K", "-"],
        input=f'url = "{url}"\n'.encode(), capture_output=True, env=env)
    if result.returncode or not result.stdout:
        reason = "TLS 握手失败" if result.returncode == 35 else "下载失败"
        if b"connection was reset" in result.stderr.lower():
            reason += "，连接被重置"
        raise DownloadError(f"{reason} (curl {result.returncode})")
    return result.stdout


def normalize(raw):
    raw = re.sub(r"^> For the complete documentation index,.*\n+", "", raw)
    if not re.search("^# .+", raw, re.M) or raw.lstrip().startswith("<!DOCTYPE"):
        raise ValueError("无效 Markdown")
    return TOKEN.sub("", raw).strip() + "\n"


def snapshot(pid, rev):
    return DATA / "sources" / pid / (rev + ".txt")


def raw_page(slug, offline=False):
    cache = CACHE / (sha(slug) + ".md")
    if offline:
        return read(cache)
    raw = download(BASE + slug + ".md").decode().replace("\r\n", "\n")
    normalize(raw)
    write(cache, raw)
    return raw


def catalog(raw):
    entries = {}
    for space, title, slug in re.findall(
        r"^( *)- \[(.+?)\]\(https://book\.leveldesignbook\.com/([a-zA-Z0-9_/-]+)\.md\)", raw, re.M
    ):
        entries.setdefault(slug, (title, len(space)//2))
    return entries


def sync(offline=False, accept=False):
    from .media import verify
    pages = load(INDEX)
    if not pages:
        raise ValueError("缺少 pages.json")
    idx = CACHE / "index.txt"
    raw = read(idx) if offline else download(BASE + "llms.txt").decode()
    items = catalog(raw)
    known = {p["slug"]: pid for pid, p in pages.items()}
    missing = {s for s, pid in known.items() if s not in items and not pages[pid].get("missing")}
    new = items.keys() - known.keys()
    if "master" not in items or len(items) < 0.8 * len(pages):
        raise ValueError("索引异常，已停止")
    if new and missing and not accept:
        raise ValueError(f"疑似迁移，请先核对 pages.json\n消失 {sorted(missing)}\n新增 {sorted(new)}")
    if not offline:
        write(idx, raw)
    for slug in missing:
        pages[known[slug]]["missing"] = True

    warnings = []

    def fetch(slug):
        try:
            source = raw_page(slug, offline)
            pid = known.get(slug)
            try:
                media = verify(pid, source, offline)
            except (ValueError, OSError) as e:
                warnings.append(f"{slug} 图片未核验 {e}")
                media = load(snapshot(pid, pages[pid]["latest"]).with_suffix(".json"))
            return normalize(source), media
        except (ValueError, OSError) as e:
            print(slug, e)
            return None

    failed = []
    with ThreadPoolExecutor(5) as pool:
        for order, (slug, result) in enumerate(zip(items, pool.map(fetch, items)), 1):
            if result is None:
                failed.append(slug)
                continue
            pid = known.get(slug)
            if not pid:
                pid = "P%04d" % (max(int(k[1:]) for k in pages)+1)
                pages[pid] = {"slug": slug, "zh": slug + ".md"}
            p = pages[pid]
            title, depth = items[slug]
            source, media = result
            rev = sha(source + json.dumps(media, sort_keys=True))[:16]
            if p.get("latest") != rev or p.get("order") != order or p.get("missing"):
                print(pid, slug, p.get("latest", "+"), "->", rev, "位置", p.get("order"), "->", order)
            p.update(order=order, depth=depth, title=title, latest=rev)
            p.pop("missing", None)
            if not snapshot(pid, rev).exists():
                write(snapshot(pid, rev), source)
            if media:
                save(snapshot(pid, rev).with_suffix(".json"), media)
    if failed:
        raise ValueError(f"同步未完成，保留旧索引。失败页面 {failed}")
    save(INDEX, pages)
    for message in sorted(warnings):
        print("::warning::" + message)
    print(len(items), "pages", "missing", sorted(missing))
