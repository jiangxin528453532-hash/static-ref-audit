#!/usr/bin/env python3
"""Audit static HTML and CSS references without running project code."""
from __future__ import annotations
import argparse
from dataclasses import dataclass, asdict
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import posixpath
import re
import sys
from urllib.parse import unquote, urlsplit

VERSION = "0.1.0"
SOURCE_SUFFIXES = {".html", ".htm", ".css"}

@dataclass(frozen=True)
class Reference:
    value: str
    line: int
    kind: str

@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    reference: str
    code: str
    detail: str

# A lightweight tokenizer ignores comments and strings before matching url() and
# quoted @import forms. Escaped/dynamic CSS references are counted as skipped.
_CSS = re.compile(
    r"""(?P<comment>/\*.*?(?:\*/|$))|(?P<url>\burl\(\s*(?P<argument>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^)\s]+?)\s*\))|(?P<import>@import\s+(?P<import_arg>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'))|(?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')""",
    re.I | re.S,
)

def css_references(text: str, offset: int = 0):
    for m in _CSS.finditer(text):
        if not (m.group("url") or m.group("import")):
            continue
        arg = m.group("argument") or m.group("import_arg")
        if arg[:1] in ('"', "'") and arg[-1:] == arg[:1]:
            arg = arg[1:-1]
        yield Reference(arg, offset + text.count("\n", 0, m.start()) + 1, "css")

_TAG_ATTRS = {
    "a": {"href"}, "area": {"href"}, "link": {"href"},
    "img": {"src"}, "script": {"src"}, "audio": {"src"},
    "video": {"src", "poster"}, "source": {"src"},
    "track": {"src"}, "iframe": {"src"}, "embed": {"src"},
    "object": {"data"}, "input": {"src"},
}

class HTMLRefs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.references: list[Reference] = []
        self.has_base = False
        self.in_style = False
        self.unsupported = 0

    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        attrs = dict(attrs)
        if tag == "base" and "href" in attrs:
            self.has_base = True
        if tag == "style":
            self.in_style = True
        for key in sorted(_TAG_ATTRS.get(tag, set())):
            if attrs.get(key) is not None:
                self.references.append(Reference(attrs[key], line, f"{tag}.{key}"))
        if "srcset" in attrs:
            # srcset syntax permits commas inside data URLs. A simplistic split
            # would produce false results, so report its unsupported status.
            self.unsupported += 1
        if attrs.get("style"):
            self.references.extend(css_references(attrs["style"], line - 1))

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.references.extend(css_references(data, self.getpos()[0] - 1))

def skip_reference(value: str) -> bool:
    return (not value or value.startswith(("#", "?", "//")) or
            any(x in value for x in ("{{", "${", "<%", "\\")))

def check_ref(root: Path, source: Path, ref: Reference) -> tuple[str, str] | None:
    raw = ref.value.strip()
    if skip_reference(raw):
        return ("skip", "dynamic or non-file reference")
    try:
        parts = urlsplit(raw)
    except ValueError:
        return ("invalid_url", "malformed URL")
    if parts.scheme or parts.netloc:
        return ("skip", "external or non-file scheme")
    try:
        path = unquote(parts.path, errors="strict")
    except UnicodeDecodeError:
        return ("invalid_url", "invalid UTF-8 percent encoding")
    if not path:
        return ("skip", "empty path")
    if "\x00" in path or "\\" in path:
        return ("invalid_url", "unsupported path character")
    parent = "" if path.startswith("/") else source.parent.relative_to(root).as_posix()
    relative = posixpath.normpath(posixpath.join(parent, path.lstrip("/")))
    if relative == ".." or relative.startswith("../"):
        return ("outside_root", "path escapes project root")
    if relative == ".":
        return None if ref.kind in ("a.href", "area.href", "iframe.src") else ("not_file", "asset reference points to the root directory")
    current = root
    for component in relative.split("/"):
        try:
            names = os.listdir(current)
        except (OSError, ValueError):
            return ("missing", "parent directory is absent or unreadable")
        if component not in names:
            # Detect mismatch even on a case-insensitive development machine.
            similar = [x for x in names if x.casefold() == component.casefold()]
            if similar:
                return ("case_mismatch", "requested spelling differs from on-disk name")
            return ("missing", "file or directory does not exist")
        current = current / component
        try:
            current.resolve().relative_to(root)
        except (ValueError, RuntimeError, OSError):
            return ("outside_root", "symlink escapes root or cannot be resolved")
    if not current.exists():
        return ("missing", "target does not exist")
    if current.is_dir() and ref.kind not in ("a.href", "area.href", "iframe.src"):
        return ("not_file", "asset reference points to a directory")
    if not (current.is_file() or current.is_dir()):
        return ("not_file", "target is not a regular file or directory")
    return None

def scan(root: Path, excludes: set[str]) -> dict:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError("root must be an existing directory")
    findings: list[Finding] = []
    files = references = skipped = 0
    def onerror(_):
        findings.append(Finding(".", 0, "", "read_error", "directory cannot be listed"))
    for directory, dirs, names in os.walk(root, topdown=True, followlinks=False, onerror=onerror):
        dirs[:] = sorted(d for d in dirs if d not in excludes and not (Path(directory)/d).is_symlink())
        for name in sorted(names):
            source = Path(directory)/name
            if source.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            rel = source.relative_to(root).as_posix()
            if source.is_symlink() or not source.is_file():
                skipped += 1
                continue
            files += 1
            try:
                text = source.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError):
                findings.append(Finding(rel, 0, "", "read_error", "source unreadable or not UTF-8"))
                continue
            if source.suffix.lower() == ".css":
                refs = list(css_references(text))
            else:
                parser = HTMLRefs()
                try:
                    parser.feed(text)
                    parser.close()
                except (ValueError, AssertionError):
                    findings.append(Finding(rel, 0, "", "parse_error", "HTML parser could not finish"))
                    continue
                refs = parser.references
                skipped += parser.unsupported
                if parser.has_base:
                    skipped += len(refs)
                    continue
            for ref in refs:
                result = check_ref(root, source, ref)
                if result and result[0] == "skip":
                    skipped += 1
                    continue
                references += 1
                if result:
                    findings.append(Finding(rel, ref.line, ref.value.split("?", 1)[0].split("#", 1)[0], *result))
    return {"files": files, "references": references, "skipped": skipped,
            "findings": [asdict(f) for f in findings]}

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="static project root")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument("--exclude-dir", action="append", default=[], metavar="NAME",
                   help="additional directory basename to skip (repeatable)")
    p.add_argument("--version", action="version", version=VERSION)
    args = p.parse_args(argv)
    try:
        report = scan(args.root, {".git", "node_modules", ".venv", "__pycache__"} | set(args.exclude_dir))
    except (ValueError, OSError):
        print("static-ref-audit: invalid or unreadable root", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        for f in report["findings"]:
            print(f"{f['file']!r}:{f['line']} {f['code']} {f['reference']!r}: {f['detail']}")
        print(f"files={report['files']} references={report['references']} skipped={report['skipped']} issues={len(report['findings'])}")
    return 1 if report["findings"] else 0

if __name__ == "__main__":
    raise SystemExit(main())
