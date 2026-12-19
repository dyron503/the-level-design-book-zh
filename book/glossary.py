"""Manage the shared Markdown glossary. No network or automatic term discovery."""
import csv
import re
import unicodedata
from pathlib import Path

from .sync import read, snapshot, write

FILE = Path("appendix/glossary.md")
HEADER = "| 英文 | 中文 | 备注 |\n| --- | --- | --- |"
TITLE = "# 术语表"
INTRO = "按英文首字母查找。多个适用译名用“／”分隔，具体用法见备注。"


def key(term):
    term = unicodedata.normalize("NFKC", term).casefold()
    return re.sub(r"\s+\(", "(", " ".join(term.split()))


def group(term):
    return term[0].upper() if term[0].isascii() and term[0].isalpha() else "其他"


def validate(rows):
    seen = {}
    for en, zh, note in rows:
        if not en or not zh or not all(part.strip() for part in re.split("[／/]", zh)):
            raise ValueError(f"英文和中文不能为空 {en!r}")
        if key(en) in seen:
            raise ValueError(f"重复或冲突的术语 {en}（{seen[key(en)]}、{zh}）")
        seen[key(en)] = zh


def render(rows):
    validate(rows)
    result = [TITLE, "", INTRO]
    section = None
    for en, zh, note in sorted(rows, key=lambda row: (group(row[0]), key(row[0]))):
        if group(en) != section:
            section = group(en)
            result.extend(["", "## " + section, "", HEADER])
        result.append(f"| {en} | {zh} | {note} |")
    return "\n".join(result) + "\n"


def parse(text, strict=True):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines[:2] != [TITLE, INTRO]:
        raise ValueError("术语表标题或说明行不符合模板")
    rows = []
    i = 2
    while i < len(lines):
        if not re.fullmatch(r"## (?:[A-Za-z]|其他)", lines[i]) or lines[i+1:i+3] != HEADER.splitlines():
            raise ValueError(f"分组或表头错误 {lines[i]}")
        i += 3
        start = i
        while i < len(lines) and not lines[i].startswith("## "):
            line = lines[i]
            fields = re.split(r"(?<!\\)\|", line)
            if len(fields) != 5 or fields[0] or fields[-1]:
                raise ValueError(f"术语行必须包含三列 {line}")
            rows.append(tuple(x.strip() for x in fields[1:4]))
            i += 1
        if i == start:
            raise ValueError("存在空分组")
    validate(rows)
    if strict and render(rows) != text:
        raise ValueError("术语排序或格式不一致，请执行 python -m book glossary sort")
    return rows


def check():
    rows = parse(read(FILE))
    if "(appendix/glossary.md)" not in read(Path("SUMMARY.md")):
        raise ValueError("SUMMARY.md 缺少术语表入口")
    print(f"术语表检查通过，共 {len(rows)} 条")
    return rows


def import_csv(path, columns, existing):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        names = reader.fieldnames or []
        if len(set(columns)) != len(columns) or any(names.count(c) != 1 for c in columns):
            raise ValueError(f"请核对列名，CSV 中的列为 {names}")
        rows = list(existing)
        for row in reader:
            if None in row or any(row[c] is None for c in columns):
                raise ValueError(f"CSV 第 {reader.line_num} 行列数异常")
            cells = ["<br>".join(row[c].strip().replace("|", "&#124;").splitlines())
                     for c in columns]
            item = tuple((cells + [""])[:3])
            if item not in existing:
                rows.append(item)
    validate(rows)
    return rows


def add_parser(commands):
    sub = commands.add_parser("glossary").add_subparsers(dest="action", required=True)
    sub.add_parser("sort")
    sub.add_parser("search").add_argument("query")
    sub.add_parser("check").add_argument("pid", nargs="?", type=str.upper)
    imp = sub.add_parser("import-csv")
    imp.add_argument("path", type=Path)
    imp.add_argument("--english", default="英文")
    imp.add_argument("--chinese", default="中文")
    imp.add_argument("--note", help="显式指定可公开的备注列")
    imp.add_argument("--apply", action="store_true")


def missing_terms(rows, en, zh):
    en = re.sub(r"https?://\S+|<[^>]+>", " ", en)
    for term, target, note in rows:
        if target == "待译" or not re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", en, re.I):
            continue
        variants = re.split("[／/]", target)
        variants.extend(re.findall(r"(?:^|<br>)迭代译名：([^<]+)", note))
        if not any(word.strip() in zh for word in variants):
            yield term, "／".join(variants)


def run(args, pages, draft):
    if args.action == "sort":
        write(FILE, render(parse(read(FILE), strict=False)))
        return check()
    if args.action == "import-csv":
        old = parse(read(FILE))
        columns = [args.english, args.chinese] + ([args.note] if args.note else [])
        rows = import_csv(args.path, columns, old)
        print(f"新增 {len(rows)-len(old)} 条")
        if args.apply:
            write(FILE, render(rows))
        else:
            print(render(rows[len(old):]))
            print("仅预览，核对后加 --apply 写入")
        return
    if args.action == "search":
        hits = [row for row in parse(read(FILE)) if key(args.query) in key(" ".join(row))]
        for row in hits:
            print(" | ".join(row))
        if not hits:
            print("未找到匹配术语")
        return
    rows = check()
    if args.pid:
        if args.pid not in pages:
            raise ValueError("未知章节编号")
        folder = draft(args.pid)
        page = pages[args.pid]
        if (folder / "state.json").exists():
            en, zh = read(folder / "en.md"), read(folder / "zh.md")
        else:
            en, zh = read(snapshot(args.pid, page["latest"])), read(Path(page["zh"]))
        # Advisory only, explicitly requested by the translator.
        for term, target in missing_terms(rows, en, zh):
            print(f"请人工核对 {term} → {target}")
