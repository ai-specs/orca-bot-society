#!/usr/bin/env python3
"""检查仓库内的相对链接与锚点。

用法：python3 scripts/check_links.py
断链时逐条列出，并以退出码 1 结束，便于在提交前核对。
"""

import pathlib
import re
import sys
from collections import Counter


def slug(heading):
    """按 GitHub 的规则把标题变成锚点：小写、去标点、空格换连字符，汉字保留。"""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\u4e00-\u9fff\- ]", "", s)
    return s.replace(" ", "-")


def anchors(text):
    seen = Counter()
    result = {}
    for heading in re.findall(r"(?m)^#{1,6} (.+)$", text):
        key = slug(heading)
        result[f"{key}-{seen[key]}" if seen[key] else key] = heading
        seen[key] += 1
    return result


def main():
    root = pathlib.Path(__file__).resolve().parents[1]
    files = [p for p in root.rglob("*.md") if ".git" not in p.parts]
    targets = {p.resolve(): anchors(p.read_text()) for p in files}

    broken = []
    total = 0
    with_anchor = 0
    for path in files:
        for m in re.finditer(r"\[([^\]]*)\]\(([^)\s]+)\)", path.read_text()):
            text, link = m.group(1), m.group(2)
            total += 1
            if link.startswith(("http://", "https://", "mailto:")):
                continue
            file_part, _, fragment = link.partition("#")
            target = (path.parent / file_part).resolve() if file_part else path.resolve()
            where = path.relative_to(root)
            if file_part and not target.exists():
                broken.append(f"{where}: 文件不存在 —— [{text}]({link})")
                continue
            if fragment:
                with_anchor += 1
                if fragment not in targets[target]:
                    broken.append(f"{where}: 锚点不存在 —— [{text}]({link})")

    print(f"检查 {len(files)} 个文件、{total} 条链接，其中带锚点 {with_anchor} 条")
    for item in broken:
        print("  " + item)
    print("没有断链" if not broken else f"断链 {len(broken)} 条")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
