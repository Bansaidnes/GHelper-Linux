#!/usr/bin/env python3
"""Render docs/site/*.md to one JSON file for the website: {nav, pages{slug: {title, description,
html, toc, text}}}. Needs `markdown` and `pygments`."""
from __future__ import annotations

import argparse
import html as htmlmod
import json
import os
import re
import struct
import sys

import markdown

HERE = os.path.dirname(os.path.abspath(__file__))
CALLOUT = re.compile(r'<blockquote>\s*<p>\[!(NOTE|TIP|WARNING|CAUTION|IMPORTANT)\]\s*(?:<br\s*/?>)?\s*', re.S)
LINK = re.compile(r'href="(?!https?:|mailto:|#)([^"#]+?)\.md(#[^"]*)?"')
TAG = re.compile(r"<[^>]+>")


def front_matter(src: str) -> tuple[dict, str]:
    if not src.startswith("---\n"):
        raise ValueError("missing front matter")
    head, body = src[4:].split("\n---\n", 1)
    meta = {}
    for line in head.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, body


def resolve(slug: str, target: str) -> str:
    """'features/gpu' from 'features/fans-and-power' linking 'gpu.md', or 'features/gpu.md' from the root."""
    base = os.path.dirname(slug)
    path = os.path.normpath(os.path.join(base, target)) if not target.startswith("/") else target.lstrip("/")
    if not os.path.exists(os.path.join(HERE, path + ".md")):
        path = os.path.normpath(target.lstrip("/"))           # root-relative fallback
    return path


def callouts(html: str) -> str:
    # Markdown joins "> [!NOTE] ..." and a following "> [!WARNING] ..." into one blockquote: split them again
    html = re.sub(r'(?<!<blockquote>)\n<p>\[!(NOTE|TIP|WARNING|CAUTION|IMPORTANT)\]',
                  r'\n</blockquote>\n<blockquote>\n<p>[!\1]', html)
    def repl(m):
        kind = m.group(1).lower()
        label = {"note": "Note", "tip": "Tip", "warning": "Warning", "caution": "Caution",
                 "important": "Important"}[kind]
        return f'<aside class="callout callout-{kind}"><p class="callout-title">{label}</p><p>'
    out, pos = [], 0
    for m in CALLOUT.finditer(html):
        end = html.find("</blockquote>", m.end())
        out.append(html[pos:m.start()])
        out.append(repl(m) + html[m.end():end] + "</aside>")
        pos = end + len("</blockquote>")
    out.append(html[pos:])
    return "".join(out)


def render(slug: str, src: str, known: set[str], problems: list[str]) -> dict:
    meta, body = front_matter(src)
    if meta.get("source"):                      # body taken from another Markdown file (one source of truth)
        with open(os.path.join(HERE, meta["source"]), encoding="utf-8") as f:
            lines = f.read().splitlines()
        if lines and lines[0].startswith("# "):
            lines = lines[1:]                       # its own title: the page has one
        lines = ["#" + ln if ln.startswith("# ") else ln for ln in lines]
        body = body + "\n" + "\n".join(lines) + "\n"
    md = markdown.Markdown(extensions=["tables", "fenced_code", "codehilite", "toc", "attr_list", "sane_lists"],
                           extension_configs={"codehilite": {"guess_lang": False, "css_class": "hl"},
                                              "toc": {"toc_depth": "2-3", "permalink": False}})
    html = md.convert(body)
    html = callouts(html)
    if "[!" in TAG.sub("", re.sub(r"<code>.*?</code>", "", html, flags=re.S)):
        problems.append(f"{slug}: callout marker left in the page")

    def link(m):
        target = resolve(slug, m.group(1))
        if target not in known:
            problems.append(f"{slug}: broken link {m.group(1)}.md")
        return f'href="{target}{m.group(2) or ""}" data-doc="1"'
    html = LINK.sub(link, html)
    def size(m):                                 # width/height on screenshots, so the page doesn't jump as they load
        src = m.group(1)
        if src.startswith("http"):
            return m.group(0)
        path = os.path.join(HERE, src)
        if not os.path.exists(path):
            problems.append(f"{slug}: missing image {src}")
            return m.group(0)
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] != b"\x89PNG\r\n\x1a\n":
            return m.group(0)
        w, h = struct.unpack(">II", head[16:24])
        return f'{m.group(0)} width="{w}" height="{h}"'
    html = re.sub(r'<img[^>]*?src="([^"]+)"', size, html)
    toc = [{"id": t["id"], "text": htmlmod.unescape(t["name"]), "level": t["level"]}
           for t in _flat(md.toc_tokens)]
    text = re.sub(r"\s+", " ", htmlmod.unescape(TAG.sub(" ", html))).strip()
    if "title" not in meta:
        problems.append(f"{slug}: no title")
    return {"title": meta.get("title", slug), "description": meta.get("description", ""), "html": html,
            "toc": toc, "text": text}


def _flat(tokens):
    for t in tokens:
        yield t
        yield from _flat(t.get("children", []))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "pages.json"))
    args = ap.parse_args(argv)
    with open(os.path.join(HERE, "nav.json")) as f:
        nav = json.load(f)
    slugs = [p for group in nav for p in group["pages"]]
    known, problems, pages = set(slugs), [], {}
    for slug in slugs:
        path = os.path.join(HERE, slug + ".md")
        if not os.path.exists(path):
            problems.append(f"{slug}: no file")
            continue
        with open(path, encoding="utf-8") as f:
            try:
                pages[slug] = render(slug, f.read(), known, problems)
            except ValueError as e:
                problems.append(f"{slug}: {e}")
    nav_out = [{"title": g["title"], "pages": [{"slug": s, "title": pages[s]["title"]} for s in g["pages"] if s in pages]}
               for g in nav]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"nav": nav_out, "pages": pages}, f, ensure_ascii=False, separators=(",", ":"))
    for p in problems:
        print("warning:", p, file=sys.stderr)
    print(f"{len(pages)} pages -> {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
