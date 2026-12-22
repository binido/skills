#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

MAX_ISSUES = 20
STATE_TTL_SECONDS = 24 * 60 * 60
BLOAT_CASE_THRESHOLD = 8
BLOAT_LINE_THRESHOLD = 200
BLOAT_MOCK_THRESHOLD = 4
NON_GIT_WALK_DEPTH = 4

PATH_KEYS = (
    "Path",
    "TargetFile",
    "AbsolutePath",
    "file_path",
    "filePath",
    "target_file",
    "path",
)
LIST_KEYS = ("paths", "files")

PATCH_PATTERNS = (
    re.compile(r"^\*\*\* (?:Update|Add) File:\s*(.+?)\s*$", re.MULTILINE),
    re.compile(r"^\*\*\* Move to:\s*(.+?)\s*$", re.MULTILINE),
    re.compile(r"^\+\+\+ (?:b/)?(.+?)\s*$", re.MULTILINE),
)
PATCH_SUMMARY_RE = re.compile(r"^[AM]\s+(.+?)\s*$", re.MULTILINE)
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)

TEST_DIR_NAMES = frozenset({"tests", "test", "__tests__", "spec", "specs"})
TMP_DIR_NAMES = frozenset({"tmp", "_tmp"})
IGNORED_DIRS = frozenset({
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "dist",
    "build",
    "target",
    "vendor",
    ".next",
    ".nuxt",
    "coverage",
})

CODE_EXTENSIONS = frozenset({
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".kts",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".dart",
    ".scala",
    ".ex",
    ".exs",
    ".cpp",
    ".cc",
    ".cxx",
    ".c",
    ".h",
    ".hpp",
})

HELPER_NAMES = frozenset({
    "conftest.py",
    "__init__.py",
    "setup.py",
    "setup.js",
    "setup.ts",
    "test_helper.rb",
    "spec_helper.rb",
    "rails_helper.rb",
})
HELPER_STEMS = frozenset({
    "conftest",
    "helpers",
    "helper",
    "utils",
    "util",
    "fixtures",
    "fixture",
    "factories",
    "factory",
    "mocks",
    "stubs",
    "common",
    "_common",
})

TEMP_TEST_NAME_RE = re.compile(
    r"(?:^test_tmp_|^tmp_test_|_tmp_test\.|\.tmp\.(?:test|spec)\.)",
    re.IGNORECASE,
)

PERMANENT_TEST_NAME_PATTERNS = (
    re.compile(r"^test_.+\.py$"),
    re.compile(r"^.+_test\.py$"),
    re.compile(r"^.+[._](?:test|spec)\.(?:[cm]?[jt]sx?)$"),
    re.compile(r"^.+_test\.(?:go|rs|rb|exs|dart)$"),
    re.compile(r"^.+_spec\.rb$"),
    re.compile(r"^.+Tests?\.(?:java|kt|kts|cs|php|swift|scala)$"),
    re.compile(r"^.+Spec\.(?:java|kt|kts|scala)$"),
)

COMMENT_LINE_RE = re.compile(r"^\s*(?:#(?!\[)|//|/\*|\*)")

TEST_CASE_PATTERNS = (
    re.compile(r"^\s*(?:async\s+)?def\s+test_[A-Za-z0-9_]*\s*\("),
    re.compile(r"^\s*(?:it|test)\s*(?:\.\s*(?:each|concurrent)\s*)?\("),
    re.compile(r"^\s*func\s+Test[A-Z0-9_][A-Za-z0-9_]*\s*\("),
    re.compile(r"^\s*#\[(?:[A-Za-z0-9_:]+::)?test\b"),
    re.compile(r"^\s*(?:@Test\b|\[(?:Fact|Theory|Test|TestMethod)\b)"),
    re.compile(r"^\s*(?:public\s+)?function\s+test[A-Z0-9_][A-Za-z0-9_]*\s*\("),
    re.compile(r"^\s*(?:it|test)\s+[\"']"),
)

ONLY_PATTERNS = (
    re.compile(r"^\s*(?:it|test|describe|context|suite)\s*\.\s*only\s*\("),
    re.compile(r"^\s*(?:fit|fdescribe|fcontext)\s*\("),
)

SKIP_PATTERNS = (
    re.compile(r"^\s*@(?:pytest\.mark\.skip|unittest\.skip)\b(?!\s*(?:if|unless)\b)", re.IGNORECASE),
    re.compile(r"^\s*(?:it|test|describe|context|suite)\s*\.\s*skip\s*\("),
    re.compile(r"^\s*(?:xit|xtest|xdescribe|xcontext)\s*\("),
    re.compile(r"^\s*[A-Za-z_][A-Za-z0-9_]*\.Skip(?:f|Now)?\s*\("),
    re.compile(r"^\s*#\[ignore\b"),
    re.compile(r"^\s*(?:@Disabled\b|@Ignore\b|\[Ignore\b)"),
)

TAUTOLOGY_PATTERNS = (
    re.compile(r"^\s*assert\s+True\s*(?:#.*)?$"),
    re.compile(r"^\s*assert\s+1\s*==\s*1\s*(?:#.*)?$"),
    re.compile(r"^\s*expect\s*\(\s*true\s*\)\s*\.\s*to(?:Be|Equal|StrictEqual)\s*\(\s*true\s*\)"),
    re.compile(r"^\s*(?:self\.)?assertTrue\s*\(\s*(?:True|true)\s*\)"),
)

ASSERTION_MARKER_RE = re.compile(
    r"\b(?:assert|assert_[a-z0-9_]+|expect|should|raises|rejects|throws|"
    r"require|verify|check|refute|flunk|fail|panic|should_panic|"
    r"assertTrue|assertFalse|assertEqual|assertEquals|assertNotEqual|"
    r"assertRaises|assertIn|assertIs|assertThat|Assert|Assertions)\b"
    r"|\b[a-zA-Z_]\w*\.(?:Error|Errorf|Fatal|Fatalf|Fail|FailNow)\s*\("
    r"|\bassert(?:_eq|_ne)?!\s*\("
)

MOCK_CHECK_RE = re.compile(
    r"\.(?:assert_called(?:_once|_with|_once_with)?|assert_not_called|"
    r"assert_any_call|assert_has_calls|toHaveBeenCalled(?:With|Times|LastCalledWith)?)\b"
    r"|\b(?:EXPECT_CALL|ExpectCall)\s*\("
)


def emit(payload: dict[str, Any]) -> None:
    """Пишет JSON-ответ хука в stdout."""
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def empty_response(host: str, event: str) -> dict[str, Any]:
    """Отдает пустой ответ в формате хоста и события."""
    if host == "agy" and event == "stop":
        return {"decision": ""}
    return {}


def detect_host(explicit: str | None, payload: dict[str, Any]) -> str:
    """Определяет хост по флагу или форме входного JSON."""
    if explicit:
        return explicit
    agy_keys = ("conversationId", "toolCall", "continuationActive", "invocationNum")
    if any(key in payload for key in agy_keys):
        return "agy"
    return "codex"


def detect_event(explicit: str | None, payload: dict[str, Any]) -> str:
    """Определяет событие хука по флагу или имени из payload."""
    if explicit:
        return explicit
    raw = str(payload.get("hookEventName") or payload.get("hook_event_name") or "").strip()
    mapping = {
        "PostToolUse": "post-tool-use",
        "PreInvocation": "pre-invocation",
        "Stop": "stop",
    }
    return mapping.get(raw, raw.lower())


def resolve_cwd(payload: dict[str, Any]) -> Path:
    """Возвращает рабочую директорию агента из payload."""
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        return Path(cwd)
    workspaces = payload.get("workspacePaths")
    if isinstance(workspaces, list) and workspaces and isinstance(workspaces[0], str):
        return Path(workspaces[0])
    return Path.cwd()


def state_file_path(payload: dict[str, Any], cwd: Path) -> Path:
    """Вычисляет путь к файлу состояния текущей сессии."""
    artifact_dir = payload.get("artifactDirectoryPath")
    plugin_data = os.environ.get("PLUGIN_DATA", "").strip()
    if isinstance(artifact_dir, str) and artifact_dir.strip():
        base = Path(artifact_dir) / "scratch"
    elif plugin_data:
        base = Path(plugin_data)
    else:
        base = Path(tempfile.gettempdir()) / "binido-test-hook"

    session_key = str(
        payload.get("conversationId")
        or payload.get("session_id")
        or payload.get("thread_id")
        or cwd
    )
    digest = hashlib.sha256(session_key.encode("utf-8", errors="ignore")).hexdigest()[:16]
    return base / f"test-check-{digest}.json"


def empty_state() -> dict[str, Any]:
    """Возвращает пустую структуру состояния сессии."""
    return {
        "touched_tests": [],
        "tmp_files": [],
        "tmp_dirs": [],
        "pending_msgs": [],
        "nudged_bloat": {},
    }


def load_state(path: Path) -> dict[str, Any]:
    """Читает состояние сессии, возвращая пустую структуру при ошибке."""
    if not path.is_file():
        return empty_state()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return empty_state()
    if not isinstance(data, dict):
        return empty_state()

    def str_list(key: str) -> list[str]:
        val = data.get(key)
        return [item for item in val if isinstance(item, str)] if isinstance(val, list) else []

    nudged = data.get("nudged_bloat")
    return {
        "touched_tests": str_list("touched_tests"),
        "tmp_files": str_list("tmp_files"),
        "tmp_dirs": str_list("tmp_dirs"),
        "pending_msgs": str_list("pending_msgs"),
        "nudged_bloat": nudged if isinstance(nudged, dict) else {},
    }


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Атомарно сохраняет состояние сессии и подчищает устаревшие файлы."""
    has_data = any(
        state.get(key)
        for key in ("touched_tests", "tmp_files", "tmp_dirs", "pending_msgs", "nudged_bloat")
    )
    if not has_data:
        try:
            path.unlink()
        except OSError:
            pass
        return

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": int(time.time()),
            "touched_tests": state.get("touched_tests", []),
            "tmp_files": state.get("tmp_files", []),
            "tmp_dirs": state.get("tmp_dirs", []),
            "pending_msgs": state.get("pending_msgs", []),
            "nudged_bloat": state.get("nudged_bloat", {}),
        }
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass

    prune_old_states(path.parent)


def prune_old_states(directory: Path) -> None:
    """Удаляет файлы состояния старше суток."""
    cutoff = time.time() - STATE_TTL_SECONDS
    try:
        for entry in directory.glob("test-check-*.json"):
            try:
                if entry.stat().st_mtime < cutoff:
                    entry.unlink()
            except OSError:
                pass
    except OSError:
        pass


def extract_patch_paths(text: str) -> list[str]:
    """Достает пути файлов из текста apply_patch или unified diff."""
    found: list[str] = []
    for pattern in PATCH_PATTERNS:
        for match in pattern.finditer(text):
            candidate = match.group(1).strip().strip('"').strip("'")
            if candidate and candidate != "/dev/null":
                found.append(candidate)
    return found


def extract_paths_from_obj(obj: Any) -> list[str]:
    """Собирает пути файлов из аргументов тула в форматах AGY, Codex и Claude."""
    found: list[str] = []
    if isinstance(obj, str):
        return extract_patch_paths(obj)
    if not isinstance(obj, dict):
        return found

    for key in PATH_KEYS:
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            found.append(val.strip())

    for key in LIST_KEYS:
        val = obj.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str) and item.strip():
                    found.append(item.strip())

    for val in obj.values():
        if isinstance(val, str) and ("*** " in val or "+++ " in val):
            found.extend(extract_patch_paths(val))
        elif isinstance(val, dict):
            found.extend(extract_paths_from_obj(val))

    return found


def extract_edited_files(payload: dict[str, Any], cwd: Path) -> list[Path]:
    """Возвращает уникальные существующие файлы, затронутые текущим вызовом тула."""
    raw_paths: list[str] = []

    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        raw_paths.extend(extract_paths_from_obj(tool_call.get("args")))

    if "tool_input" in payload:
        raw_paths.extend(extract_paths_from_obj(payload.get("tool_input")))

    tool_name = str(payload.get("tool_name") or "").lower()
    if not raw_paths and tool_name in ("apply_patch", "applypatch"):
        for resp_key in ("tool_response", "tool_output"):
            resp = payload.get(resp_key)
            if isinstance(resp, str):
                raw_paths.extend(m.group(1).strip() for m in PATCH_SUMMARY_RE.finditer(resp))
            elif isinstance(resp, dict):
                for val in resp.values():
                    if isinstance(val, str):
                        raw_paths.extend(
                            m.group(1).strip() for m in PATCH_SUMMARY_RE.finditer(val)
                        )

    resolved: list[Path] = []
    seen: set[str] = set()
    for raw in raw_paths:
        path = Path(raw)
        if not path.is_absolute():
            path = cwd / path
        try:
            real = path.resolve()
        except OSError:
            continue
        if not real.is_file():
            continue
        key = str(real)
        if key not in seen:
            seen.add(key)
            resolved.append(real)
    return resolved


def relative_parts(path: Path, cwd: Path) -> tuple[str, ...]:
    """Возвращает части пути относительно cwd, чтобы не цеплять системный /tmp."""
    try:
        return path.resolve().relative_to(cwd.resolve()).parts
    except (ValueError, OSError):
        return path.parts


def display_path(path: Path, cwd: Path) -> str:
    """Форматирует путь относительно cwd, если файл лежит внутри проекта."""
    try:
        return str(path.resolve().relative_to(cwd.resolve()))
    except (ValueError, OSError):
        return str(path)


def find_temp_test_dir(path: Path, cwd: Path) -> Path | None:
    """Находит папку tmp внутри директории тестов для переданного файла."""
    parts = relative_parts(path, cwd)
    dir_parts = parts[:-1]
    lowered = [part.lower() for part in dir_parts]

    seen_test_dir = False
    tmp_index: int | None = None
    for idx, part in enumerate(lowered):
        if part in TEST_DIR_NAMES:
            seen_test_dir = True
        elif seen_test_dir and part in TMP_DIR_NAMES:
            tmp_index = idx
            break

    if tmp_index is None:
        return None

    try:
        base = cwd.resolve()
        path.resolve().relative_to(base)
        return base.joinpath(*dir_parts[: tmp_index + 1])
    except (ValueError, OSError):
        return Path(*dir_parts[: tmp_index + 1])


def is_temp_test_path(path: Path, cwd: Path) -> bool:
    """Определяет, является ли файл временным тестом по папке tmp или имени."""
    if find_temp_test_dir(path, cwd) is not None:
        return True
    return bool(TEMP_TEST_NAME_RE.search(path.name))


def has_test_case_definition(lines: list[str]) -> bool:
    """Проверяет, есть ли в файле хотя бы одно объявление тестового кейса."""
    for line in lines:
        if COMMENT_LINE_RE.match(line):
            continue
        if any(pattern.search(line) for pattern in TEST_CASE_PATTERNS):
            return True
    return False


def is_permanent_test_path(path: Path, cwd: Path, lines: list[str] | None = None) -> bool:
    """Определяет, относится ли файл к постоянному тестовому сьюту."""
    if is_temp_test_path(path, cwd):
        return False

    name = path.name
    lower_name = name.lower()
    if lower_name.endswith(".d.ts") or lower_name in HELPER_NAMES:
        return False
    if path.suffix.lower() not in CODE_EXTENSIONS:
        return False
    if path.stem.lower() in HELPER_STEMS:
        return False

    if any(pattern.match(name) for pattern in PERMANENT_TEST_NAME_PATTERNS):
        return True

    parts = [part.lower() for part in relative_parts(path, cwd)[:-1]]
    if any(part in TEST_DIR_NAMES for part in parts):
        if lines is None:
            lines = read_lines(path)
        return has_test_case_definition(lines)
    return False


def read_lines(path: Path) -> list[str]:
    """Читает строки текстового файла, возвращая пустой список при ошибке."""
    try:
        return path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []


def changed_lines_in_git(path: Path) -> set[int] | None:
    """Отдает номера измененных относительно HEAD строк или None для нового файла."""
    try:
        tracked = subprocess.run(
            ["git", "-C", str(path.parent), "ls-files", "--error-unmatch", "--", path.name],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if tracked.returncode != 0:
            return None

        diff = subprocess.run(
            [
                "git",
                "-C",
                str(path.parent),
                "diff",
                "--unified=0",
                "--no-color",
                "HEAD",
                "--",
                path.name,
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if diff.returncode != 0:
            return None
    except (OSError, subprocess.SubprocessError):
        return None

    lines: set[int] = set()
    for match in HUNK_RE.finditer(diff.stdout):
        start = int(match.group(1))
        count = int(match.group(2)) if match.group(2) is not None else 1
        if count > 0:
            lines.update(range(start, start + count))
    return lines


def inspect_permanent_test(path: Path, cwd: Path) -> dict[str, Any]:
    """Ищет жесткие дефекты и признаки раздувания в измененных строках теста."""
    lines = read_lines(path)
    if not lines or not is_permanent_test_path(path, cwd, lines):
        return {"hard": [], "cases": 0, "lines": 0, "mocks": 0}

    changed = changed_lines_in_git(path)
    is_new_file = changed is None
    short = display_path(path, cwd)

    hard: list[str] = []
    added_cases = 0
    added_nonempty = 0
    added_mocks = 0
    total_cases = 0
    has_any_assertion = False

    for lineno, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or COMMENT_LINE_RE.match(line):
            continue

        is_case = any(pattern.search(line) for pattern in TEST_CASE_PATTERNS)
        if is_case:
            total_cases += 1
        if not has_any_assertion and ASSERTION_MARKER_RE.search(line):
            has_any_assertion = True

        if changed is not None and lineno not in changed:
            continue

        added_nonempty += 1
        if is_case:
            added_cases += 1
        if MOCK_CHECK_RE.search(line):
            added_mocks += 1

        if any(pattern.search(line) for pattern in ONLY_PATTERNS):
            hard.append(f"{short}:{lineno} leftover focused test (.only / fit)")
        elif any(pattern.search(line) for pattern in SKIP_PATTERNS):
            hard.append(f"{short}:{lineno} unconditional skip added (skip / ignore)")
        elif any(pattern.search(line) for pattern in TAUTOLOGY_PATTERNS):
            hard.append(f"{short}:{lineno} tautological assertion (assert True / expect(true))")

    if is_new_file and total_cases > 0 and not has_any_assertion:
        hard.append(f"{short} new test file has no assertions")

    return {
        "hard": hard,
        "cases": added_cases,
        "lines": added_nonempty,
        "mocks": added_mocks,
    }


def discover_temp_tests(cwd: Path) -> list[Path]:
    """Находит временные тестовые файлы в текущих изменениях git или в рабочей папке."""
    found: list[Path] = []
    seen: set[str] = set()

    def add_if_temp(candidate: Path) -> None:
        try:
            real = candidate.resolve()
        except OSError:
            return
        if not real.is_file():
            return
        if not is_temp_test_path(real, cwd):
            return
        key = str(real)
        if key not in seen:
            seen.add(key)
            found.append(real)

    try:
        inside = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if inside.returncode == 0:
            repo_root = Path(inside.stdout.strip())
            status = subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo_root),
                    "status",
                    "--porcelain",
                    "--untracked-files=all",
                ],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if status.returncode == 0:
                for raw_line in status.stdout.splitlines():
                    if len(raw_line) < 4:
                        continue
                    code = raw_line[:2]
                    if "D" in code:
                        continue
                    rel = raw_line[3:].strip()
                    if " -> " in rel:
                        rel = rel.split(" -> ", 1)[1].strip()
                    rel = rel.strip('"')
                    candidate = repo_root / rel
                    add_if_temp(candidate)
                return found
    except (OSError, subprocess.SubprocessError):
        pass

    base = cwd.resolve()
    base_depth = len(base.parts)
    for root, dirs, files in os.walk(base):
        root_path = Path(root)
        depth = len(root_path.parts) - base_depth
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        if depth >= NON_GIT_WALK_DEPTH:
            dirs[:] = []
        for filename in files:
            add_if_temp(root_path / filename)
    return found


def is_empty_dir(path: Path) -> bool:
    """Проверяет, что директория существует и не содержит файлов или подпапок."""
    if not path.is_dir():
        return False
    try:
        return next(path.iterdir(), None) is None
    except OSError:
        return False


def format_post_message(hard_issues: list[str], bloat_notes: list[str]) -> str:
    """Собирает сообщение PostToolUse или PreInvocation для агента."""
    lines = ["[test-check] Review test changes:"]
    shown_hard = hard_issues[:MAX_ISSUES]
    lines.extend(f"- {item}" for item in shown_hard)
    hidden = len(hard_issues) - len(shown_hard)
    if hidden > 0:
        lines.append(f"- ... and {hidden} more")
    lines.extend(f"- {note}" for note in bloat_notes)
    lines.append(
        "Follow test-style: keep durable tests on real contracts/risks, fold homogeneous "
        "variants into parameterized tests, and put one-off checks in tests/tmp."
    )
    return "\n".join(lines)


def format_stop_message(
    temp_files: list[Path],
    empty_tmp_dirs: list[Path],
    hard_issues: list[str],
    cwd: Path,
) -> str:
    """Собирает сообщение Stop-блокировки с незавершенными хвостами тестов."""
    lines = ["[test-check] Check tests before finishing:"]
    if temp_files:
        lines.append("Leftover temporary test files:")
        for path in temp_files[:MAX_ISSUES]:
            lines.append(f"- {display_path(path, cwd)}")
        if len(temp_files) > MAX_ISSUES:
            lines.append(f"- ... and {len(temp_files) - MAX_ISSUES} more")
    if empty_tmp_dirs:
        lines.append("Leftover empty tmp test directories:")
        for directory in empty_tmp_dirs[:MAX_ISSUES]:
            lines.append(f"- {display_path(directory, cwd)}/")
    if hard_issues:
        lines.append("Issues in modified permanent tests:")
        for issue in hard_issues[:MAX_ISSUES]:
            lines.append(f"- {issue}")
        if len(hard_issues) > MAX_ISSUES:
            lines.append(f"- ... and {len(hard_issues) - MAX_ISSUES} more")

    if temp_files or empty_tmp_dirs:
        lines.append(
            "If the task is complete, delete temporary test files and empty tmp directories, "
            "promoting only long-term contracts to the main suite per test-style. "
            "If you are pausing mid-task to ask the user, you may keep them until completion."
        )
    if hard_issues:
        lines.append(
            "Remove leftover .only, unconditional skip/ignore, assertion-less tests, "
            "and tautologies (see test-style / clean-tests)."
        )
    return "\n".join(lines)


def should_nudge_bloat(prev: dict[str, int] | None, cases: int, lines_count: int, mocks: int) -> bool:
    """Решает, нужно ли напомнить о раздувании теста, не спамя на каждую мелкую правку."""
    triggers_now = (
        cases >= BLOAT_CASE_THRESHOLD
        or lines_count >= BLOAT_LINE_THRESHOLD
        or mocks >= BLOAT_MOCK_THRESHOLD
    )
    if not triggers_now:
        return False
    if not prev:
        return True
    return (
        cases >= prev.get("cases", 0) + 4
        or lines_count >= prev.get("lines", 0) + 100
        or mocks >= prev.get("mocks", 0) + 3
    )


def handle_post_tool_use(
    host: str,
    payload: dict[str, Any],
    cwd: Path,
    state_path: Path,
) -> dict[str, Any]:
    """Отслеживает временные тесты и проверяет постоянные тесты после правки."""
    if payload.get("error") or payload.get("tool_error"):
        return {}

    files = extract_edited_files(payload, cwd)
    if not files:
        return {}

    state = load_state(state_path)
    touched_tests = set(state["touched_tests"])
    tmp_files = set(state["tmp_files"])
    tmp_dirs = set(state["tmp_dirs"])
    pending_msgs = list(state["pending_msgs"])
    nudged_bloat: dict[str, Any] = dict(state["nudged_bloat"])

    hard_issues: list[str] = []
    bloat_notes: list[str] = []

    for path in files:
        key = str(path)
        if is_temp_test_path(path, cwd):
            tmp_files.add(key)
            tmp_dir = find_temp_test_dir(path, cwd)
            if tmp_dir is not None:
                tmp_dirs.add(str(tmp_dir))
            continue

        report = inspect_permanent_test(path, cwd)
        file_hard = report["hard"]
        if file_hard:
            touched_tests.add(key)
            hard_issues.extend(file_hard)
        else:
            touched_tests.discard(key)

        cases = report["cases"]
        lines_count = report["lines"]
        mocks = report["mocks"]
        prev = nudged_bloat.get(key) if isinstance(nudged_bloat.get(key), dict) else None
        if should_nudge_bloat(prev, cases, lines_count, mocks):
            short = display_path(path, cwd)
            if cases >= BLOAT_CASE_THRESHOLD or lines_count >= BLOAT_LINE_THRESHOLD:
                bloat_notes.append(
                    f"{short}: added {cases} test cases (+{lines_count} lines) - "
                    "check for same-branch duplicates, parameterization, or moving one-off checks to tmp"
                )
            if mocks >= BLOAT_MOCK_THRESHOLD:
                bloat_notes.append(
                    f"{short}: added {mocks} mock-call assertions - "
                    "confirm they verify an external contract, not implementation details"
                )
            nudged_bloat[key] = {"cases": cases, "lines": lines_count, "mocks": mocks}

    state["touched_tests"] = sorted(touched_tests)
    state["tmp_files"] = sorted(tmp_files)
    state["tmp_dirs"] = sorted(tmp_dirs)
    state["nudged_bloat"] = nudged_bloat

    if not hard_issues and not bloat_notes:
        save_state(state_path, state)
        return {}

    message = format_post_message(hard_issues, bloat_notes)
    if host == "agy":
        pending_msgs.append(message)
        state["pending_msgs"] = pending_msgs[-3:]
        save_state(state_path, state)
        return {}

    save_state(state_path, state)
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": message,
        }
    }


def handle_pre_invocation(host: str, state_path: Path) -> dict[str, Any]:
    """Передает в AGY накопленные замечания по тестам перед следующим вызовом модели."""
    if host != "agy" or not state_path.is_file():
        return {}

    state = load_state(state_path)
    pending_msgs = state.get("pending_msgs") or []
    if not pending_msgs:
        return {}

    state["pending_msgs"] = []
    save_state(state_path, state)
    combined = "\n\n".join(pending_msgs)
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": combined,
                }
            }
        ]
    }


def handle_stop(host: str, payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Проверяет на Stop забытые временные тесты и жесткие дефекты постоянных тестов."""
    clean = empty_response(host, "stop")

    if host == "agy":
        reason = payload.get("terminationReason")
        if payload.get("continuationActive"):
            save_state(state_path, empty_state())
            return clean
        if reason not in (None, "", "NO_TOOL_CALL"):
            return clean
    else:
        if payload.get("stop_hook_active"):
            save_state(state_path, empty_state())
            return clean

    state = load_state(state_path)
    tracked_tests = [Path(p) for p in state.get("touched_tests", [])]
    tracked_tmp_files = [Path(p) for p in state.get("tmp_files", [])]
    tracked_tmp_dirs = [Path(p) for p in state.get("tmp_dirs", [])]

    # Очистка до проверки страхует от повторной блокировки, даже если хост
    # не выставит continuationActive или stop_hook_active.
    save_state(state_path, empty_state())

    temp_map: dict[str, Path] = {}
    for candidate in tracked_tmp_files + discover_temp_tests(cwd):
        try:
            real = candidate.resolve()
        except OSError:
            continue
        if real.is_file() and is_temp_test_path(real, cwd):
            temp_map[str(real)] = real
    remaining_tmp_files = [temp_map[key] for key in sorted(temp_map)]

    empty_tmp_dirs = [
        directory for directory in sorted(set(tracked_tmp_dirs))
        if is_empty_dir(directory)
    ]

    hard_issues: list[str] = []
    for test_path in tracked_tests:
        if test_path.is_file():
            hard_issues.extend(inspect_permanent_test(test_path, cwd)["hard"])

    if not remaining_tmp_files and not empty_tmp_dirs and not hard_issues:
        return clean

    message = format_stop_message(remaining_tmp_files, empty_tmp_dirs, hard_issues, cwd)
    if host == "agy":
        return {"decision": "continue", "reason": message}
    return {"decision": "block", "reason": message}


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Разбирает аргументы командной строки хука."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--host", choices=("agy", "codex", "claude"))
    parser.add_argument("--event", choices=("post-tool-use", "pre-invocation", "stop"))
    args, _ = parser.parse_known_args(argv)
    return args


def main(argv: list[str] | None = None) -> int:
    """Точка входа хука, всегда завершается с кодом 0 чтобы не ломать цикл агента."""
    args = parse_args(sys.argv[1:] if argv is None else argv)
    host = args.host or "codex"
    event = args.event or ""

    if os.environ.get("TEST_HOOK_DISABLE") == "1":
        emit(empty_response(host, event))
        return 0

    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            payload = {}

        host = detect_host(args.host, payload)
        event = detect_event(args.event, payload)
        cwd = resolve_cwd(payload)
        state_path = state_file_path(payload, cwd)

        if event == "post-tool-use":
            result = handle_post_tool_use(host, payload, cwd, state_path)
        elif event == "pre-invocation":
            result = handle_pre_invocation(host, state_path)
        elif event == "stop":
            result = handle_stop(host, payload, cwd, state_path)
        else:
            result = empty_response(host, event)

        emit(result)
    except Exception:
        emit(empty_response(host, event))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
