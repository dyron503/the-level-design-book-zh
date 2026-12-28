import argparse
import difflib
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

from . import glossary
from .media import MANIFEST, localize
from .sync import (BASE, DATA, INDEX, load, normalize, raw_page, read, save,
                   sha, snapshot, sync, write)

SUMMARY = Path("SUMMARY.md")
LINK = re.compile(
    r"""(\]\(<?|(?:href|src)=["']|^cover: *)"""
    r"""((?<=["'<])[^"'<> \n][^"'<>\n]*|(?:[^\s"'()<>]|\([^()\n]*\))+)""", re.M)
HEADER = re.compile(r"\A(?:---\n.*?\n---\n\s*)?# [^\n]+\n?", re.S)


def draft(pid):
    return DATA / "drafts" / "active" / pid


def content(path):
    return read(path) if path.exists() else ""


def placeholder(text):
    return not HEADER.sub("", text, count=1).strip()


def rebase(text, old, new):
    def move(m):
        url, sep, anchor = m[2].partition("#")
        if not url or ":" in url or url.startswith("//"):
            return m[0]
        target = Path(url[1:]) if url.startswith("/") else old / url
        value = Path(os.path.relpath(target, new)).as_posix()
        return m[1] + value + ("/" if url.endswith("/") else "") + sep + anchor
    return LINK.sub(move, text)


def translated(text, pages):
    links = {BASE + slug + ".md": p["zh"] for p in pages.values()
             for slug in [p["slug"], *p.get("aliases", [])]
             if not placeholder(content(Path(p["zh"])))}
    def convert(m):
        url, sep, anchor = m[2].partition("#")
        return m[1] + "/" + links[url] + sep + anchor if url in links else m[0]
    return LINK.sub(convert, text)


def status(pid, p):
    if p.get("missing"):
        return "下线待核"
    if (draft(pid) / "state.json").exists():
        return "翻译中" if load(draft(pid)/"state.json")["rev"] == p["latest"] else "翻译中·有更新"
    if p.get("reviewed"):
        return "已审" if p["reviewed"] == p["latest"] else "待更新"
    path = Path(p["zh"])
    return ("占位" if placeholder(read(path)) else "待核对") if path.exists() else "新增"


def start(pid, pages, keep=False):
    p = pages[pid]
    folder = draft(pid)
    state = folder / "state.json"
    work = folder / "zh.md"
    info = load(state)
    retry = info.get("pending", {})
    if info and not retry:
        print(work, info["rev"])
        return
    if not info and work.exists():
        raise ValueError("存在未登记草稿，请检查 " + str(work))
    target = Path(p["zh"])
    zh = content(target)
    rev = info.get("rev", p["latest"])
    snap = snapshot(pid, rev)
    source = read(snap)
    try:
        raw = raw_page(p["slug"], True)
    except FileNotFoundError:
        raw = ""
    if not raw or normalize(raw) != source:
        raw = raw_page(p["slug"])
    if normalize(raw) != source:
        raise ValueError("上游已有新版，请先 sync")
    pending = {}
    keep = info.get("keep", keep)
    source = localize(pid, raw, source, load(snap.with_suffix(".json")), keep, pending)
    if pending:
        print(f"还有 {len(pending)} 张图片待补，可以先翻译。重试请运行 python -m book start {pid}")
    if retry:
        records = load(MANIFEST)[pid]
        for path in (folder / "en.md", work):
            original = text = read(path)
            for key, marker in retry.items():
                if key not in pending:
                    relative = Path(os.path.relpath(records[key]["path"], folder)).as_posix()
                    text = text.replace(marker, relative)
            if text != original:
                write(path, text)
        save(state, dict(info, pending=pending))
        print(work, rev)
        return
    en = rebase(translated(source, pages), Path("."), folder)
    write(folder / "en.md", en)
    if placeholder(zh):
        body = HEADER.sub(lambda _: zh.rstrip()+"\n", en, count=1) if zh.strip() else en
    else:
        body = rebase(zh, target.parent, folder)
    write(work, body)
    save(state, dict(rev=rev, base=sha(zh), target=p["zh"], pending=pending, keep=keep))
    print(work, rev)


def check_images(text, parent):
    for m in LINK.finditer(text):
        url = unquote(m[2])
        if ".gitbook/assets/" in url and ":" not in url and not (parent/url).is_file():
            raise ValueError("图片缺失 " + url)


def toc_patch(pages, p, body):
    toc = read(SUMMARY)
    if f"({p['zh']})" in toc:
        return toc
    title = re.search("^# (.+)", body, re.M)
    if not title:
        raise ValueError("缺少一级标题")
    for prev in sorted(pages.values(), key=lambda v: -v["order"]):
        if prev["order"] >= p["order"]:
            continue
        pos = toc.find("(" + prev["zh"] + ")")
        if pos >= 0:
            if prev["depth"] < p["depth"] - 1:
                raise ValueError("请先添加父章节")
            end = toc.find("\n", pos)
            indent = "  " * max(0, p["depth"] - 1)
            line = f"{indent}* [{title[1]}]({p['zh']})\n"
            return toc.rstrip()+"\n"+line if end < 0 else toc[:end+1]+line+toc[end+1:]
    raise ValueError("请手动确认目录位置")


def show(a, b, before, after):
    print("".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True),
                                       str(before), str(after))))


def finish(pid, pages, rev, apply):
    p = pages[pid]
    folder = draft(pid)
    state = load(folder/"state.json")
    path = Path(p["zh"])
    old = content(path)
    if not state or rev != state["rev"] or not snapshot(pid, rev).exists():
        raise ValueError("请指定开稿时的版本")
    if p["zh"] != state["target"] or sha(old) != state["base"]:
        raise ValueError("中文文件已变化，请手动合并")
    body = rebase(read(folder/"zh.md"), folder, path.parent)
    if "book-pending:" in body:
        raise ValueError(f"译文仍有待补图片，请重新运行 python -m book start {pid}")
    if placeholder(body) or body.count("broken-reference") > old.count("broken-reference"):
        raise ValueError("正文为空或存在失效链接")
    check_images(body, path.parent)
    toc = toc_patch(pages, p, body)
    show(old, body, path, "zh.md")
    show(read(SUMMARY), toc, SUMMARY, SUMMARY)
    if not apply:
        print("预览完成，确认后加 --apply")
        return
    if old != body:
        write(path, body)
    if toc != read(SUMMARY):
        write(SUMMARY, toc)
    p["reviewed"] = rev
    save(INDEX, pages)
    folder.rename(folder.with_name(pid + "-" + rev + "-" + str(os.stat(folder).st_mtime_ns)))


def main():
    parser = argparse.ArgumentParser(prog="python -m book")
    commands = parser.add_subparsers(dest="cmd", required=True)
    glossary.add_parser(commands)
    commands.add_parser("status")
    commands.add_parser("check")
    sync_cmd = commands.add_parser("sync")
    sync_cmd.add_argument("--accept-changes", action="store_true")
    for name in ("start", "diff", "finish"):
        cmd = commands.add_parser(name)
        cmd.add_argument("pid", type=str.upper)
        if name == "start":
            cmd.add_argument("--keep-original", action="store_true")
        if name == "finish":
            cmd.add_argument("--rev", required=True)
            cmd.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    pages = load(INDEX)
    if args.cmd == "glossary":
        return glossary.run(args, pages, draft)
    if args.cmd == "sync":
        return sync(accept=args.accept_changes)
    if args.cmd in ("status", "check"):
        if args.cmd == "check":
            glossary.check()
        if len({p["zh"] for p in pages.values()}) != len(pages):
            raise ValueError("中文路径冲突")
        for pid, p in sorted(pages.items(), key=lambda item: item[1]["order"]):
            if args.cmd == "status":
                print(pid, status(pid, p), p["title"], p["zh"], p["latest"])
            else:
                for rev in {p["latest"], p.get("reviewed", p["latest"])}:
                    read(snapshot(pid, rev))
                path = Path(p["zh"])
                if f"({path.as_posix()})" in read(SUMMARY):
                    check_images(read(path), path.parent)
        return
    pid = args.pid
    if pid not in pages:
        parser.error("编号不存在")
    p = pages[pid]
    if args.cmd == "start":
        start(pid, pages, args.keep_original)
    elif args.cmd == "finish":
        finish(pid, pages, args.rev, args.apply)
    else:
        base = p.get("reviewed")
        latest = snapshot(pid, p["latest"])
        old = snapshot(pid, base) if base else None
        print(status(pid, p), p["zh"], BASE+p["slug"])
        show(read(old) if old else "", read(latest), base or "未核对", p["latest"])
        show(content(old.with_suffix(".json")) if old else "",
             content(latest.with_suffix(".json")), "old images", "new images")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
