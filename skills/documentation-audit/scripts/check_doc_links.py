#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

SKIP_DIRS = {
    ".git",
    "node_modules",
    "target",
    "dist",
    "build",
    ".venv",
    "venv",
    "vendor",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    ".next",
    ".nuxt",
}

ROOT_DOC_NAMES = {
    "readme",
    "contributing",
    "security",
    "changelog",
    "architecture",
    "code_of_conduct",
    "support",
    "governance",
}

DOC_DIR_NAMES = {"docs", "doc", "documentation"}

SPECIAL_GITHUB_FRAGMENTS = {"gh-dark-mode-only", "gh-light-mode-only"}
GITHUB_LINE_FRAGMENT_RE = re.compile(r"^L\d+(?:C\d+)?(?:-L\d+(?:C\d+)?)?$")

FENCE_OPEN_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
ATX_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
REF_DEF_RE = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*<?([^\s>]+)>?")
HTML_HEADING_RE = re.compile(r"<h[1-6]\b[^>]*>(.*?)</h[1-6]>", re.IGNORECASE)
HTML_ID_RE = re.compile(r"""\b(?:id|name)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
HTML_TAG_RE = re.compile(r"<(img|source|a)\b([^>]*)>", re.IGNORECASE)
ATTR_RE = re.compile(r"""\b(src|srcset|href)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.IGNORECASE)
REF_LINK_RE = re.compile(r"(!?)\[([^\]]+)\]\[([^\]]*)\]")

WORKFLOW_BADGE_RE = re.compile(
    r"github\.com/([^/]+)/([^/]+)/actions/workflows/([^/?#]+)",
    re.IGNORECASE,
)
PLACEHOLDER_URL_RE = re.compile(
    r"(?:github\.com/(?:owner|your-?username|your-?org|username|org)/(?:repo|project|repository)\b"
    r"|https?://(?:your-domain|example-repo)\.example\b)",
    re.IGNORECASE,
)


def find_repo_root(start: Path) -> Path:
    """Returns nearest parent directory containing .git, or start itself."""
    cur = start.resolve()
    if cur.is_file():
        cur = cur.parent
    for candidate in (cur, *cur.parents):
        if (candidate / ".git").exists():
            return candidate
    return cur


def get_github_repo_slug(repo_root: Path) -> str | None:
    """Returns owner/repo lowercase slug from git origin remote if available."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_root), "config", "--get", "remote.origin.url"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", out, re.IGNORECASE)
    return m.group(1).lower() if m else None


def discover_markdown_files(targets: list[Path], repo_root: Path) -> list[Path]:
    """Collects Markdown files from explicit paths or default repo doc locations."""
    found: set[Path] = set()
    if targets:
        for target in targets:
            resolved = target.resolve()
            if resolved.is_file():
                found.add(resolved)
            elif resolved.is_dir():
                for root, dirs, files in os.walk(resolved):
                    dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                    for name in files:
                        if name.lower().endswith((".md", ".mdx")):
                            found.add(Path(root) / name)
        return sorted(found)

    for entry in sorted(repo_root.iterdir()):
        if entry.is_file() and entry.suffix.lower() in {".md", ".mdx"}:
            stem = entry.stem.lower().split(".")[0]
            if stem in ROOT_DOC_NAMES or entry.name.lower().startswith("readme"):
                found.add(entry)
        elif entry.is_dir() and entry.name.lower() in DOC_DIR_NAMES:
            for root, dirs, files in os.walk(entry):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for name in files:
                    if name.lower().endswith((".md", ".mdx")):
                        found.add(Path(root) / name)
    return sorted(found)


def strip_inline_code(line: str) -> str:
    """Replaces backtick inline code spans with spaces while preserving length."""
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "`":
            ticks = 1
            while i + ticks < n and line[i + ticks] == "`":
                ticks += 1
            end = line.find("`" * ticks, i + ticks)
            if end != -1:
                out.append(" " * (end + ticks - i))
                i = end + ticks
                continue
        out.append(line[i])
        i += 1
    return "".join(out)


def clean_lines_skipping_code(text: str) -> list[tuple[int, str]]:
    """Returns 1-based line numbers and lines outside fenced code and HTML comments."""
    result: list[tuple[int, str]] = []
    fence_char = ""
    fence_len = 0
    in_comment = False

    for lineno, raw in enumerate(text.splitlines(), 1):
        if fence_char:
            close_re = re.compile(rf"^\s{{0,3}}{re.escape(fence_char)}{{{fence_len},}}\s*$")
            if close_re.match(raw):
                fence_char = ""
                fence_len = 0
            continue

        m_open = FENCE_OPEN_RE.match(raw)
        if m_open:
            token = m_open.group(1)
            # Backtick info strings cannot contain backticks in CommonMark.
            rest = raw[m_open.end():]
            if token[0] == "~" or "`" not in rest:
                fence_char = token[0]
                fence_len = len(token)
                continue

        line = raw
        if in_comment:
            end_idx = line.find("-->")
            if end_idx == -1:
                continue
            line = line[end_idx + 3:]
            in_comment = False

        while "<!--" in line:
            start_idx = line.find("<!--")
            end_idx = line.find("-->", start_idx + 4)
            if end_idx == -1:
                line = line[:start_idx]
                in_comment = True
                break
            line = line[:start_idx] + line[end_idx + 3:]

        result.append((lineno, line))
    return result


def github_slug(heading: str) -> str:
    """Computes a GitHub-compatible heading anchor slug."""
    text = re.sub(r"\s+#+\s*$", "", heading.strip())
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("`", "")
    text = text.lower()
    chars: list[str] = []
    for ch in text:
        if ch.isalnum() or ch in {"_", "-", " "}:
            chars.append(ch)
    return "".join(chars).replace(" ", "-")


def extract_anchors(md_path: Path, cache: dict[Path, set[str]]) -> set[str]:
    """Extracts all valid heading slugs and explicit HTML ids from a Markdown file."""
    resolved = md_path.resolve()
    if resolved in cache:
        return cache[resolved]

    anchors: set[str] = set()
    counts: dict[str, int] = {}
    try:
        text = resolved.read_text(encoding="utf-8", errors="replace")
    except OSError:
        cache[resolved] = anchors
        return anchors

    for _, line in clean_lines_skipping_code(text):
        for attr_id in HTML_ID_RE.findall(line):
            anchors.add(attr_id.lower())

        m_atx = ATX_HEADING_RE.match(line)
        headings = [m_atx.group(2)] if m_atx else HTML_HEADING_RE.findall(line)
        for heading in headings:
            base = github_slug(heading)
            if not base:
                continue
            seen = counts.get(base, 0)
            slug = base if seen == 0 else f"{base}-{seen}"
            counts[base] = seen + 1
            anchors.add(slug)

    cache[resolved] = anchors
    return anchors


def iter_inline_md_links(line: str) -> list[tuple[bool, str]]:
    """Extracts inline Markdown links and images while handling nested parentheses."""
    items: list[tuple[bool, str]] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "[" or (line[i] == "!" and i + 1 < n and line[i + 1] == "["):
            is_img = line[i] == "!"
            start = i + 2 if is_img else i + 1
            # Match link text allowing one level of nested brackets for image badges.
            depth = 1
            j = start
            while j < n and depth > 0:
                if line[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if line[j] == "[":
                    depth += 1
                elif line[j] == "]":
                    depth -= 1
                j += 1
            if depth == 0 and j < n and line[j] == "(":
                k = j + 1
                pdepth = 1
                while k < n and pdepth > 0:
                    if line[k] == "\\" and k + 1 < n:
                        k += 2
                        continue
                    if line[k] == "(":
                        pdepth += 1
                    elif line[k] == ")":
                        pdepth -= 1
                    k += 1
                if pdepth == 0:
                    raw_dest = line[j + 1 : k - 1].strip()
                    dest = parse_md_destination(raw_dest)
                    if dest:
                        items.append((is_img, dest))
                    # Continue scanning inside link text when a link wraps an image badge.
                    if not is_img and "![" in line[start : j - 1]:
                        i = start
                        continue
                    i = k
                    continue
        i += 1
    return items


def parse_md_destination(raw_dest: str) -> str:
    """Strips optional angle brackets and title from a Markdown link destination."""
    if not raw_dest:
        return ""
    if raw_dest.startswith("<"):
        end = raw_dest.find(">")
        return raw_dest[1:end].strip() if end != -1 else raw_dest[1:].strip()
    return raw_dest.split()[0]


def check_target(
    md_path: Path,
    lineno: int,
    target: str,
    is_image: bool,
    repo_root: Path,
    repo_slug: str | None,
    anchor_cache: dict[Path, set[str]],
) -> list[dict]:
    """Validates one link or media target and returns any detected issues."""
    issues: list[dict] = []
    rel_file = str(md_path.relative_to(repo_root)) if md_path.is_relative_to(repo_root) else str(md_path)

    if not target or target.startswith(("mailto:", "tel:", "data:", "javascript:")):
        return issues

    parsed = urlparse(target)
    if parsed.scheme in {"http", "https"}:
        if PLACEHOLDER_URL_RE.search(target):
            issues.append({
                "file": rel_file,
                "line": lineno,
                "kind": "placeholder_url",
                "target": target,
                "message": "URL appears to contain an unfilled repository placeholder.",
            })
        m_wf = WORKFLOW_BADGE_RE.search(target)
        if m_wf:
            url_slug = f"{m_wf.group(1)}/{m_wf.group(2)}".lower()
            wf_file = unquote(m_wf.group(3))
            wf_dir = repo_root / ".github" / "workflows"
            if (repo_slug is None or url_slug == repo_slug) and wf_dir.is_dir():
                if not (wf_dir / wf_file).exists():
                    issues.append({
                        "file": rel_file,
                        "line": lineno,
                        "kind": "broken_workflow_badge",
                        "target": target,
                        "message": f"Workflow file .github/workflows/{wf_file} does not exist.",
                    })
        return issues

    if parsed.scheme:
        return issues

    raw_path = unquote(parsed.path)
    fragment = unquote(parsed.fragment)

    if not raw_path:
        if not fragment or fragment in SPECIAL_GITHUB_FRAGMENTS or GITHUB_LINE_FRAGMENT_RE.match(fragment):
            return issues
        anchors = extract_anchors(md_path, anchor_cache)
        if fragment.lower() not in anchors:
            issues.append({
                "file": rel_file,
                "line": lineno,
                "kind": "broken_anchor",
                "target": target,
                "message": f"Heading anchor #{fragment} not found in {rel_file}.",
            })
        return issues

    if raw_path.startswith("/"):
        dest_path = (repo_root / raw_path.lstrip("/")).resolve()
    else:
        dest_path = (md_path.parent / raw_path).resolve()

    if not dest_path.exists():
        kind = "broken_image" if is_image else "broken_link"
        issues.append({
            "file": rel_file,
            "line": lineno,
            "kind": kind,
            "target": target,
            "message": f"Target path does not exist: {raw_path}",
        })
        return issues

    if (
        fragment
        and dest_path.is_file()
        and dest_path.suffix.lower() in {".md", ".mdx"}
        and fragment not in SPECIAL_GITHUB_FRAGMENTS
        and not GITHUB_LINE_FRAGMENT_RE.match(fragment)
    ):
        anchors = extract_anchors(dest_path, anchor_cache)
        if fragment.lower() not in anchors:
            issues.append({
                "file": rel_file,
                "line": lineno,
                "kind": "broken_anchor",
                "target": target,
                "message": f"Heading anchor #{fragment} not found in {raw_path}.",
            })
    return issues


def check_file(
    md_path: Path,
    repo_root: Path,
    repo_slug: str | None,
    anchor_cache: dict[Path, set[str]],
) -> tuple[list[dict], int]:
    """Scans one Markdown file and returns issues plus count of external URLs skipped."""
    text = md_path.read_text(encoding="utf-8", errors="replace")
    cleaned = clean_lines_skipping_code(text)

    ref_defs: dict[str, tuple[int, str]] = {}
    for lineno, line in cleaned:
        m_def = REF_DEF_RE.match(line)
        if m_def:
            ref_defs[m_def.group(1).strip().lower()] = (lineno, m_def.group(2))

    issues: list[dict] = []
    external_urls = 0
    seen_entries: set[tuple[int, str, bool]] = set()

    def handle(lineno: int, target: str, is_image: bool) -> None:
        nonlocal external_urls
        key = (lineno, target, is_image)
        if key in seen_entries:
            return
        seen_entries.add(key)
        if urlparse(target).scheme in {"http", "https"}:
            external_urls += 1
        issues.extend(check_target(md_path, lineno, target, is_image, repo_root, repo_slug, anchor_cache))

    for lineno, raw_line in cleaned:
        line = strip_inline_code(raw_line)

        if REF_DEF_RE.match(line):
            continue

        for is_img, dest in iter_inline_md_links(line):
            handle(lineno, dest, is_img)

        for m_ref in REF_LINK_RE.finditer(line):
            is_img = m_ref.group(1) == "!"
            label = (m_ref.group(3) or m_ref.group(2)).strip().lower()
            if label in ref_defs:
                handle(lineno, ref_defs[label][1], is_img)

        for m_tag in HTML_TAG_RE.finditer(line):
            tag_name = m_tag.group(1).lower()
            attrs = m_tag.group(2)
            for m_attr in ATTR_RE.finditer(attrs):
                attr_name = m_attr.group(1).lower()
                val = (m_attr.group(2) or m_attr.group(3) or m_attr.group(4) or "").strip()
                if not val:
                    continue
                if attr_name == "srcset":
                    for part in val.split(","):
                        url_tok = part.strip().split()[0] if part.strip() else ""
                        if url_tok:
                            handle(lineno, url_tok, True)
                elif attr_name == "src" and tag_name in {"img", "source"}:
                    handle(lineno, val, True)
                elif attr_name == "href" and tag_name == "a":
                    handle(lineno, val, False)

    return issues, external_urls


def main() -> int:
    """Runs local Markdown link, image, anchor, and workflow-badge checks."""
    parser = argparse.ArgumentParser(
        description="Check local links, images, heading anchors, and workflow badges in Markdown."
    )
    parser.add_argument("paths", nargs="*", help="Markdown files or directories to scan (default: repo root docs + docs/).")
    parser.add_argument("--repo-root", help="Repository root directory (auto-detected from .git if omitted).")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    parser.add_argument("--fail-on-issues", action="store_true", help="Exit with code 1 if any issue is found.")
    args = parser.parse_args()

    targets = [Path(p) for p in args.paths]
    start_hint = targets[0] if targets else Path.cwd()
    repo_root = Path(args.repo_root).resolve() if args.repo_root else find_repo_root(start_hint)
    repo_slug = get_github_repo_slug(repo_root)
    files = discover_markdown_files(targets, repo_root)

    anchor_cache: dict[Path, set[str]] = {}
    all_issues: list[dict] = []
    total_external = 0

    for md_path in files:
        file_issues, ext_count = check_file(md_path, repo_root, repo_slug, anchor_cache)
        all_issues.extend(file_issues)
        total_external += ext_count

    payload = {
        "repo_root": str(repo_root),
        "files_checked": [str(f.relative_to(repo_root)) if f.is_relative_to(repo_root) else str(f) for f in files],
        "issues": all_issues,
        "external_urls_not_fetched": total_external,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Checked {len(files)} Markdown file(s) under {repo_root}")
        print(f"Found {len(all_issues)} local/static issue(s) ({total_external} external URL(s) not fetched offline)")
        for item in all_issues:
            print(f"- {item['file']}:{item['line']} [{item['kind']}] {item['message']} ({item['target']})")

    if args.fail_on_issues and all_issues:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
