#!/usr/bin/env python3
from __future__ import annotations

import argparse
import difflib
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
MAX_SNAPSHOT_BYTES = 1_048_576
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

SHELL_TOOL_NAMES = frozenset({
    "run_command",
    "bash",
    "shell",
    "shell_command",
    "exec_command",
    "local_shell",
})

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
    ("python", re.compile(r"^\s*@(?:pytest\.mark\.skip|unittest\.skip)\b(?!\s*(?:if|unless)\b)", re.IGNORECASE)),
    ("js", re.compile(r"^\s*(?:it|test|describe|context|suite)\s*\.\s*skip\s*\(")),
    ("js", re.compile(r"^\s*(?:xit|xtest|xdescribe|xcontext)\s*\(")),
    ("go", re.compile(r"^\s*(?:if\b.+\{\s*)?[A-Za-z_][A-Za-z0-9_]*\.Skip(?:f|Now)?\s*\(")),
    ("rust", re.compile(r"^\s*#\[ignore\b")),
    ("attr", re.compile(r"^\s*(?:@Disabled\b(?!On|If)|@Ignore\b|\[Ignore\b)")),
    ("dotnet", re.compile(r"^\s*\[(?:Fact|Theory)\s*\([^)]*\bSkip\s*=", re.IGNORECASE)),
)

HOLLOW_SKIP_REASONS = frozenset({
    "todo",
    "fix",
    "fixme",
    "wip",
    "skip",
    "skipped",
    "temp",
    "tmp",
    "temporary",
    "broken",
    "flaky",
    "later",
    "disabled",
    "ignore",
    "ignored",
    "pass",
    "none",
    "na",
    "n/a",
    "tbd",
    "xxx",
    "test",
})

JUSTIFIED_SKIP_HINT_RE = re.compile(
    r"(?:"
    r"\b(?:requires?|needs?|depends?|integration|e2e|external|service|server|daemon|"
    r"docker|container|postgres(?:ql)?|mysql|sqlite|redis|mongo|kafka|rabbit|s3|aws|gcp|azure|"
    r"network|internet|online|live|remote|endpoint|sandbox|cluster|"
    r"hardware|gpu|cuda|metal|vulkan|usb|serial|audio|camera|bluetooth|device|sensor|"
    r"platform|os|linux|macos|darwin|windows|win32|posix|unix|bsd|arm64|x86|arch|abi|"
    r"manual|slow|benchmark|expensive|nightly|ci|env|credential|secret|token|key|"
    r"unsupported|unavailable|only|short|feature|flag|issue|ticket|bug|gh-\d+)\b"
    r"|#\d+"
    r"|\b[A-Z]{2,}-\d+\b"
    r"|требует|интеграц|внешн|сервис|оборудован|платформ|только\s+(?:на|для)|ручн|стенд|докер|бд"
    r")",
    re.IGNORECASE,
)

TAUTOLOGY_PATTERNS = (
    re.compile(r"^\s*assert\s+True\s*(?:#.*)?$"),
    re.compile(r"^\s*assert\s+1\s*==\s*1\s*(?:#.*)?$"),
    re.compile(r"^\s*expect\s*\(\s*true\s*\)\s*\.\s*to(?:Be|Equal|StrictEqual)\s*\(\s*true\s*\)"),
    re.compile(r"^\s*(?:self\.)?assertTrue\s*\(\s*(?:True|true)\s*\)"),
)

ASSERTION_MARKER_RE = re.compile(
    r"\b(?:assert|assert_[a-z0-9_]+|expect|expect_[a-z0-9_]+|should|raises|rejects|throws|"
    r"require|require_[a-z0-9_]+|verify|verify_[a-z0-9_]+|check|check_[a-z0-9_]+|"
    r"validate|validate_[a-z0-9_]+|ensure|ensure_[a-z0-9_]+|must_[a-z0-9_]+|"
    r"match_[a-z0-9_]+|compare_[a-z0-9_]+|refute|flunk|fail|panic|should_panic|"
    r"assertTrue|assertFalse|assertEqual|assertEquals|assertNotEqual|"
    r"assertRaises|assertIn|assertIs|assertThat|expectThat|Assert|Assertions|"
    r"Validate[A-Z]\w*|Ensure[A-Z]\w*|Verify[A-Z]\w*|Check[A-Z]\w*|Expect[A-Z]\w*|Must[A-Z]\w*)\b"
    r"|\b[a-zA-Z_]\w*\.(?:Error|Errorf|Fatal|Fatalf|Fail|FailNow)\s*\("
    r"|\bassert(?:_eq|_ne|_matches)?!\s*\("
)

HELPER_IMPORT_RE = re.compile(
    r"(?:^\s*(?:from|import)\s+[^\n]*\b(?:helpers?|test_?utils?|test_?helpers?|"
    r"assertions?|matchers?|verifiers?|support|harness)\b"
    r"|from\s+['\"][^'\"]*(?:helpers?|test[-_]?utils?|assertions?|matchers?|support|harness)[^'\"]*['\"]"
    r"|require\s*\(\s*['\"][^'\"]*(?:helpers?|test[-_]?utils?|assertions?|matchers?|support|harness)[^'\"]*['\"]\s*\))",
    re.IGNORECASE,
)

GO_TEST_FUNC_RE = re.compile(r"^\s*func\s+Test[A-Z0-9_][A-Za-z0-9_]*\s*\(\s*([A-Za-z_]\w*)\s+\*testing\.T\b")
INLINE_EMPTY_BODY_PATTERNS = (
    re.compile(r"^\s*(?:it|test)\s*(?:\.\s*(?:each|concurrent)\s*)?\([^)]*=>\s*\{\s*\}\s*\)\s*;?\s*$"),
    re.compile(r"^\s*(?:it|test)\s*\([^)]*function\s*\([^)]*\)\s*\{\s*\}\s*\)\s*;?\s*$"),
    re.compile(r"^\s*func\s+Test[A-Z0-9_][A-Za-z0-9_]*\s*\([^)]*\)\s*\{\s*\}\s*$"),
    re.compile(r"^\s*(?:async\s+)?fn\s+[A-Za-z0-9_]+\s*\([^)]*\)\s*(?:->[^{]+)?\{\s*\}\s*$"),
    re.compile(r"^\s*(?:async\s+)?def\s+test_[A-Za-z0-9_]*\s*\([^)]*\)\s*(?:->[^:]+)?:\s*(?:pass|\.\.\.|return)\s*(?:#.*)?$"),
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
        "SessionStart": "session-start",
        "UserPromptSubmit": "user-prompt-submit",
        "PreToolUse": "pre-tool-use",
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


def extract_tool_name(payload: dict[str, Any]) -> str:
    """Извлекает имя вызванного инструмента из payload в форматах всех хостов."""
    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict) and isinstance(tool_call.get("name"), str):
        return tool_call["name"].strip().lower()
    raw = payload.get("tool_name")
    return raw.strip().lower() if isinstance(raw, str) else ""


def is_shell_tool(tool_name: str) -> bool:
    """Проверяет, является ли инструмент запуском shell-команды."""
    return tool_name in SHELL_TOOL_NAMES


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
        "baseline_established": False,
        "baseline_tmp_files": [],
        "baseline_tmp_dirs": [],
        "baseline_dirty_files": [],
        "touched_tests": [],
        "agent_tmp_files": [],
        "agent_tmp_dirs": [],
        "file_baselines": {},
        "shell_pre_tmp_files": None,
        "shell_pre_tmp_dirs": None,
        "had_shell_tool": False,
        "pending_msgs": [],
        "nudged_bloat": {},
        "stop_blocked": False,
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

    def str_list(key: str, fallback_key: str | None = None) -> list[str]:
        val = data.get(key)
        if not isinstance(val, list) and fallback_key:
            val = data.get(fallback_key)
        return [item for item in val if isinstance(item, str)] if isinstance(val, list) else []

    def opt_str_list(key: str) -> list[str] | None:
        val = data.get(key)
        if val is None:
            return None
        return [item for item in val if isinstance(item, str)] if isinstance(val, list) else None

    nudged = data.get("nudged_bloat")
    file_baselines = data.get("file_baselines")
    return {
        "baseline_established": bool(data.get("baseline_established", False)),
        "baseline_tmp_files": str_list("baseline_tmp_files"),
        "baseline_tmp_dirs": str_list("baseline_tmp_dirs"),
        "baseline_dirty_files": str_list("baseline_dirty_files"),
        "touched_tests": str_list("touched_tests"),
        "agent_tmp_files": str_list("agent_tmp_files", "tmp_files"),
        "agent_tmp_dirs": str_list("agent_tmp_dirs", "tmp_dirs"),
        "file_baselines": file_baselines if isinstance(file_baselines, dict) else {},
        "shell_pre_tmp_files": opt_str_list("shell_pre_tmp_files"),
        "shell_pre_tmp_dirs": opt_str_list("shell_pre_tmp_dirs"),
        "had_shell_tool": bool(data.get("had_shell_tool", False)),
        "pending_msgs": str_list("pending_msgs"),
        "nudged_bloat": nudged if isinstance(nudged, dict) else {},
        "stop_blocked": bool(data.get("stop_blocked", False)),
    }


def cleanup_turn_snapshots(state_path: Path, state: dict[str, Any]) -> None:
    """Удаляет временные снимки файлов, созданные в текущем ходе."""
    baselines = state.get("file_baselines")
    if isinstance(baselines, dict):
        for entry in baselines.values():
            if isinstance(entry, dict):
                snap = entry.get("snapshot")
                if isinstance(snap, str) and snap:
                    try:
                        Path(snap).unlink()
                    except OSError:
                        pass
    try:
        for entry in state_path.parent.glob(f"{state_path.stem}-*.snap"):
            try:
                entry.unlink()
            except OSError:
                pass
    except OSError:
        pass


def reset_turn_state(state_path: Path, state: dict[str, Any], *, stop_blocked: bool = False) -> dict[str, Any]:
    """Сбрасывает данные хода, сохраняя зафиксированную базу сессии."""
    cleanup_turn_snapshots(state_path, state)
    fresh = empty_state()
    fresh["baseline_established"] = bool(state.get("baseline_established", False))
    fresh["baseline_tmp_files"] = list(state.get("baseline_tmp_files", []))
    fresh["baseline_tmp_dirs"] = list(state.get("baseline_tmp_dirs", []))
    fresh["baseline_dirty_files"] = list(state.get("baseline_dirty_files", []))
    fresh["stop_blocked"] = stop_blocked
    return fresh


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Атомарно сохраняет состояние сессии и подчищает устаревшие файлы."""
    has_data = any(
        state.get(key)
        for key in (
            "baseline_established",
            "baseline_tmp_files",
            "baseline_tmp_dirs",
            "baseline_dirty_files",
            "touched_tests",
            "agent_tmp_files",
            "agent_tmp_dirs",
            "file_baselines",
            "shell_pre_tmp_files",
            "shell_pre_tmp_dirs",
            "had_shell_tool",
            "pending_msgs",
            "nudged_bloat",
            "stop_blocked",
        )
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
            "baseline_established": bool(state.get("baseline_established", False)),
            "baseline_tmp_files": state.get("baseline_tmp_files", []),
            "baseline_tmp_dirs": state.get("baseline_tmp_dirs", []),
            "baseline_dirty_files": state.get("baseline_dirty_files", []),
            "touched_tests": state.get("touched_tests", []),
            "agent_tmp_files": state.get("agent_tmp_files", []),
            "agent_tmp_dirs": state.get("agent_tmp_dirs", []),
            "file_baselines": state.get("file_baselines", {}),
            "shell_pre_tmp_files": state.get("shell_pre_tmp_files"),
            "shell_pre_tmp_dirs": state.get("shell_pre_tmp_dirs"),
            "had_shell_tool": bool(state.get("had_shell_tool", False)),
            "pending_msgs": state.get("pending_msgs", []),
            "nudged_bloat": state.get("nudged_bloat", {}),
            "stop_blocked": bool(state.get("stop_blocked", False)),
        }
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass

    prune_old_states(path.parent)


def prune_old_states(directory: Path) -> None:
    """Удаляет файлы состояния и снимки старше суток."""
    cutoff = time.time() - STATE_TTL_SECONDS
    try:
        for pattern in ("test-check-*.json", "test-check-*.snap"):
            for entry in directory.glob(pattern):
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


def extract_target_files(payload: dict[str, Any], cwd: Path, *, require_existing: bool) -> list[Path]:
    """Возвращает уникальные файлы из аргументов или вывода тула редактирования."""
    raw_paths: list[str] = []

    tool_call = payload.get("toolCall")
    if isinstance(tool_call, dict):
        raw_paths.extend(extract_paths_from_obj(tool_call.get("args")))

    if "tool_input" in payload:
        raw_paths.extend(extract_paths_from_obj(payload.get("tool_input")))

    tool_name = str(payload.get("tool_name") or "").lower()
    if require_existing and not raw_paths and tool_name in ("apply_patch", "applypatch"):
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
        if require_existing and not real.is_file():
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


def write_snapshot(state_path: Path, target: Path) -> str | None:
    """Сохраняет копию файла до правки агента, если файл не превышает лимит размера."""
    try:
        if target.stat().st_size > MAX_SNAPSHOT_BYTES:
            return None
        content = target.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None

    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(str(target).encode("utf-8", errors="ignore")).hexdigest()[:12]
        snap = state_path.parent / f"{state_path.stem}-{digest}.snap"
        snap.write_text(content, encoding="utf-8")
        return str(snap)
    except OSError:
        return None


def diff_changed_lines(old_lines: list[str], new_lines: list[str]) -> set[int]:
    """Возвращает 1-based номера строк, добавленных или измененных относительно снимка."""
    changed: set[int] = set()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            changed.update(range(j1 + 1, j2 + 1))
    return changed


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


def discover_dirty_files(cwd: Path) -> list[str]:
    """Возвращает незакоммиченные и неотслеживаемые файлы в git status."""
    found: list[str] = []
    try:
        inside = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if inside.returncode != 0:
            return found
        repo_root = Path(inside.stdout.strip())
        status = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain", "--untracked-files=all"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if status.returncode != 0:
            return found
    except (OSError, subprocess.SubprocessError):
        return found

    for raw_line in status.stdout.splitlines():
        if len(raw_line) < 4:
            continue
        if "D" in raw_line[:2]:
            continue
        rel = raw_line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1].strip()
        rel = rel.strip('"')
        try:
            real = (repo_root / rel).resolve()
        except OSError:
            continue
        if real.is_file():
            found.append(str(real))
    return sorted(set(found))


def discover_temp_dirs(cwd: Path) -> list[Path]:
    """Находит существующие папки tmp внутри директорий тестов в рабочей папке."""
    found: list[Path] = []
    seen: set[str] = set()
    try:
        base = cwd.resolve()
    except OSError:
        return found
    base_depth = len(base.parts)
    for root, dirs, _files in os.walk(base):
        root_path = Path(root)
        depth = len(root_path.parts) - base_depth
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        rel = relative_parts(root_path, base)
        has_test_ancestor = any(part.lower() in TEST_DIR_NAMES for part in rel)
        if has_test_ancestor:
            for d in list(dirs):
                if d.lower() in TMP_DIR_NAMES:
                    candidate = (root_path / d).resolve()
                    key = str(candidate)
                    if key not in seen:
                        seen.add(key)
                        found.append(candidate)
                    dirs.remove(d)
        if depth >= NON_GIT_WALK_DEPTH:
            dirs[:] = []
    return sorted(found)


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
                    add_if_temp(repo_root / rel)
                return sorted(found)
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
    return sorted(found)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _extract_inline_comment(line: str) -> str:
    in_quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if in_quote:
            if ch == "\\" and i + 1 < len(line):
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
            i += 1
            continue
        if ch == "#" and line[i : i + 2] != "#[":
            return line[i + 1 :].strip()
        if ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
            return line[i + 2 :].strip()
        i += 1
    return ""


def _extract_nearby_comment(lines: list[str], idx: int) -> str:
    inline = _extract_inline_comment(lines[idx])
    if inline:
        return inline
    collected: list[str] = []
    checked = 0
    for j in range(idx - 1, -1, -1):
        stripped = lines[j].strip()
        if not stripped:
            break
        if COMMENT_LINE_RE.match(lines[j]):
            text = re.sub(r"^\s*(?:#|//|/\*|\*)\s*", "", stripped).rstrip("*/").strip()
            if text:
                collected.append(text)
            checked += 1
            if checked >= 3:
                break
        elif stripped.startswith(("@", "#[", "[")):
            # Пропускаем соседние атрибуты и декораторы над тем же тестом.
            continue
        else:
            break
    collected.reverse()
    return " ".join(collected)


def _extract_skip_reason(line: str, kind: str) -> str:
    if kind == "js":
        return ""
    if kind == "rust":
        match = re.search(r'#\[ignore\s*=\s*"([^"]*)"', line)
        return match.group(1).strip() if match else ""
    if kind == "dotnet":
        match = re.search(r'Skip\s*=\s*"([^"]*)"', line, re.IGNORECASE)
        return match.group(1).strip() if match else ""
    match = re.search(r"""reason\s*=\s*['"]([^'"]*)['"]""", line)
    if match:
        return match.group(1).strip()
    match = re.search(r"""\(\s*['"]([^'"]*)['"]""", line)
    if match:
        return match.group(1).strip()
    return ""


def _is_substantive_reason(text: str) -> bool:
    cleaned = re.sub(r"[^A-Za-zА-Яа-я0-9/+._ -]+", " ", text).strip().lower()
    if not cleaned:
        return False
    tokens = [tok for tok in cleaned.split() if tok]
    if not tokens:
        return False
    if len(tokens) == 1 and tokens[0] in HOLLOW_SKIP_REASONS:
        return False
    if all(tok in HOLLOW_SKIP_REASONS for tok in tokens):
        return False
    letters = sum(1 for ch in cleaned if ch.isalpha())
    return letters >= 4


def _preceded_by_condition(lines: list[str], idx: int) -> bool:
    line = lines[idx]
    if re.search(r"^\s*if\b", line):
        return True
    cur_indent = _indent(line)
    seen = 0
    for j in range(idx - 1, -1, -1):
        prev = lines[j]
        stripped = prev.strip()
        if not stripped or COMMENT_LINE_RE.match(prev):
            continue
        seen += 1
        if seen > 4:
            break
        if _indent(prev) < cur_indent and re.match(r"^\s*(?:if|else\s+if|elif|switch|case|match)\b", prev):
            return True
        if _indent(prev) <= cur_indent and re.match(r"^\s*(?:func|def|fn|class|it|test)\b", prev):
            break
    return False


def classify_skip(lines: list[str], idx: int, kind: str) -> str | None:
    """Возвращает None для валидного пропуска, warning для спорного и hard для нарушения."""
    line = lines[idx]

    if kind == "js":
        # В Playwright/Vitest test.skip(cond, 'reason') первым аргументом идет условие, не строка.
        cond_call = re.search(r"\.\s*skip\s*\(\s*([^'\"`)\s])", line)
        if cond_call:
            return None
        if _preceded_by_condition(lines, idx):
            return None

    if kind == "go" and _preceded_by_condition(lines, idx):
        return None

    reason = _extract_skip_reason(line, kind)
    comment = _extract_nearby_comment(lines, idx)
    justification = reason or comment

    if _is_substantive_reason(justification):
        if JUSTIFIED_SKIP_HINT_RE.search(justification):
            return None
        return "warning"

    return "hard"


def find_empty_test_body_lines(lines: list[str], path: Path) -> set[int]:
    """Находит строки объявлений пустых тестов-заглушек без реального тела."""
    empty_lines: set[int] = set()
    is_python = path.suffix.lower() == ".py"

    for idx, line in enumerate(lines):
        lineno = idx + 1
        if COMMENT_LINE_RE.match(line):
            continue
        if any(pattern.search(line) for pattern in INLINE_EMPTY_BODY_PATTERNS):
            empty_lines.add(lineno)
            continue

        if is_python and re.match(r"^\s*(?:async\s+)?def\s+test_[A-Za-z0-9_]*\s*\(", line):
            def_indent = _indent(line)
            body_stmts: list[str] = []
            in_triple: str | None = None
            j = idx + 1
            while j < len(lines):
                cand = lines[j]
                stripped = cand.strip()
                if not stripped:
                    j += 1
                    continue
                if in_triple is not None:
                    if in_triple in stripped:
                        in_triple = None
                    j += 1
                    continue
                if _indent(cand) <= def_indent:
                    break
                if COMMENT_LINE_RE.match(cand):
                    j += 1
                    continue
                if not body_stmts and stripped.startswith(('"""', "'''")):
                    quote = stripped[:3]
                    if stripped.count(quote) < 2:
                        in_triple = quote
                    j += 1
                    continue
                body_stmts.append(stripped)
                j += 1
            if not body_stmts or all(stmt in ("pass", "...", "return") for stmt in body_stmts):
                empty_lines.add(lineno)
            continue

        if (
            any(pattern.search(line) for pattern in TEST_CASE_PATTERNS)
            and line.rstrip().endswith("{")
        ):
            j = idx + 1
            while j < len(lines):
                stripped = lines[j].strip()
                if not stripped or COMMENT_LINE_RE.match(lines[j]):
                    j += 1
                    continue
                if stripped.startswith("}"):
                    empty_lines.add(lineno)
                break

    return empty_lines


def has_indirect_assertion_usage(lines: list[str], path: Path) -> bool:
    """Определяет, проверяет ли файл поведение через вспомогательные функции."""
    go_param_names: set[str] = set()
    has_helper_import = False

    for line in lines:
        if COMMENT_LINE_RE.match(line):
            continue
        if HELPER_IMPORT_RE.search(line):
            has_helper_import = True
        go_match = GO_TEST_FUNC_RE.match(line)
        if go_match:
            go_param_names.add(go_match.group(1))

    if has_helper_import:
        return True

    if path.suffix.lower() == ".go" and go_param_names:
        names_re = "|".join(re.escape(name) for name in sorted(go_param_names))
        helper_call_re = re.compile(rf"\b[A-Za-z_][A-Za-z0-9_.]*\s*\(\s*(?:{names_re})\b")
        for line in lines:
            if COMMENT_LINE_RE.match(line) or GO_TEST_FUNC_RE.match(line):
                continue
            if helper_call_re.search(line):
                return True

    return False


def resolve_test_changed_lines(
    path: Path,
    file_baselines: dict[str, Any],
    baseline_dirty: set[str],
) -> tuple[set[int] | None, bool, bool]:
    """Определяет измененные агентом строки теста, флаг нового файла и неопределенность."""
    key = str(path)
    entry = file_baselines.get(key)
    if isinstance(entry, dict):
        if not entry.get("existed"):
            return None, True, False
        snap_path = entry.get("snapshot")
        if isinstance(snap_path, str) and Path(snap_path).is_file():
            old_lines = read_lines(Path(snap_path))
            new_lines = read_lines(path)
            return diff_changed_lines(old_lines, new_lines), False, False

    changed = changed_lines_in_git(path)
    is_new = changed is None
    origin_uncertain = key in baseline_dirty
    return changed, is_new, origin_uncertain


def inspect_permanent_test(
    path: Path,
    cwd: Path,
    *,
    file_baselines: dict[str, Any] | None = None,
    baseline_dirty: set[str] | None = None,
) -> dict[str, Any]:
    """Ищет жесткие дефекты, предупреждения и признаки раздувания в измененных строках теста."""
    lines = read_lines(path)
    if not lines or not is_permanent_test_path(path, cwd, lines):
        return {"hard": [], "warnings": [], "cases": 0, "lines": 0, "mocks": 0}

    changed, is_new_file, origin_uncertain = resolve_test_changed_lines(
        path,
        file_baselines or {},
        baseline_dirty or set(),
    )
    short = display_path(path, cwd)
    empty_body_lines = find_empty_test_body_lines(lines, path)

    hard: list[str] = []
    warnings: list[str] = []
    added_cases = 0
    added_nonempty = 0
    added_mocks = 0
    total_cases = 0
    has_any_assertion = False

    for idx, line in enumerate(lines):
        lineno = idx + 1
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

        if lineno in empty_body_lines:
            hard.append(f"{short}:{lineno} empty test body with no assertions")
        elif any(pattern.search(line) for pattern in ONLY_PATTERNS):
            hard.append(f"{short}:{lineno} leftover focused test (.only / fit)")
        elif any(pattern.search(line) for pattern in TAUTOLOGY_PATTERNS):
            hard.append(f"{short}:{lineno} tautological assertion (assert True / expect(true))")
        else:
            for skip_kind, skip_pattern in SKIP_PATTERNS:
                if skip_pattern.search(line):
                    verdict = classify_skip(lines, idx, skip_kind)
                    if verdict == "hard":
                        hard.append(
                            f"{short}:{lineno} unjustified skip/ignore without reason or condition"
                        )
                    elif verdict == "warning":
                        warnings.append(
                            f"{short}:{lineno} skipped test with custom reason - confirm skip is intentional"
                        )
                    break

    if (
        is_new_file
        and total_cases > 0
        and not empty_body_lines
        and not has_any_assertion
        and not has_indirect_assertion_usage(lines, path)
    ):
        warnings.append(
            f"{short} no direct assertions found - confirm behavior is asserted via a helper or add checks"
        )

    if origin_uncertain and hard:
        warnings.extend(
            f"{item} (file had uncommitted changes before task; verify origin before editing)"
            for item in hard
        )
        hard = []

    return {
        "hard": hard,
        "warnings": warnings,
        "cases": added_cases,
        "lines": added_nonempty,
        "mocks": added_mocks,
    }


def is_empty_dir(path: Path) -> bool:
    """Проверяет, что директория существует и не содержит файлов или подпапок."""
    if not path.is_dir():
        return False
    try:
        return next(path.iterdir(), None) is None
    except OSError:
        return False


def format_post_message(
    hard_issues: list[str],
    warnings: list[str],
    bloat_notes: list[str],
) -> str:
    """Собирает сообщение PostToolUse или PreInvocation для агента."""
    lines: list[str] = []
    if hard_issues:
        lines.append("[test-check] Review test issues:")
        shown_hard = hard_issues[:MAX_ISSUES]
        lines.extend(f"- {item}" for item in shown_hard)
        if len(hard_issues) > len(shown_hard):
            lines.append(f"- ... and {len(hard_issues) - len(shown_hard)} more")

    advisory = warnings + bloat_notes
    if advisory:
        if lines:
            lines.append("Advisory notes (non-blocking):")
        else:
            lines.append("[test-check] Advisory test notes (non-blocking):")
        shown_adv = advisory[:MAX_ISSUES]
        lines.extend(f"- {note}" for note in shown_adv)
        if len(advisory) > len(shown_adv):
            lines.append(f"- ... and {len(advisory) - len(shown_adv)} more")

    lines.append(
        "Follow test-style: keep durable tests on real contracts/risks, keep justified skips "
        "documented, and put one-off checks in tests/tmp."
    )
    return "\n".join(lines)


def format_stop_message(
    temp_files: list[Path],
    empty_tmp_dirs: list[Path],
    hard_issues: list[str],
    cwd: Path,
) -> str:
    """Собирает сообщение Stop-блокировки с незавершенными хвостами тестов текущей задачи."""
    lines = ["[test-check] Check tests before finishing:"]
    if temp_files:
        lines.append("Leftover temporary test files created in this task:")
        for path in temp_files[:MAX_ISSUES]:
            lines.append(f"- {display_path(path, cwd)}")
        if len(temp_files) > MAX_ISSUES:
            lines.append(f"- ... and {len(temp_files) - MAX_ISSUES} more")
    if empty_tmp_dirs:
        lines.append("Leftover empty tmp test directories created in this task:")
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
            "If the task is complete, delete temporary test files and empty tmp directories "
            "created during this task, promoting only long-term contracts to the main suite per "
            "test-style. Never delete pre-existing user files. If you are pausing mid-task to "
            "ask the user, you may keep them until completion."
        )
    if hard_issues:
        lines.append(
            "Remove leftover .only, unjustified skip/ignore, empty tests, and tautologies "
            "(see test-style / clean-tests)."
        )
    return "\n".join(lines)


def format_unknown_origin_warning(temp_files: list[Path], cwd: Path) -> str:
    """Собирает неблокирующее предупреждение для временных файлов неизвестного происхождения."""
    lines = [
        "[test-check] Notice: found temporary test files with unknown origin "
        "(not confirmed as created by the agent in this session):"
    ]
    for path in temp_files[:MAX_ISSUES]:
        lines.append(f"- {display_path(path, cwd)}")
    if len(temp_files) > MAX_ISSUES:
        lines.append(f"- ... and {len(temp_files) - MAX_ISSUES} more")
    lines.append(
        "No action is forced; verify manually and do not delete user-owned files automatically."
    )
    return "\n".join(lines)


def should_nudge_bloat(prev: dict[str, int] | None, cases: int, lines_count: int, mocks: int) -> bool:
    """Решает, нужно ли напомнить о раздувании теста, не спамя на каждую мелкую правку."""
    triggers_now = (
        cases >= BLOAT_CASE_THRESHOLD
        or (cases > 0 and lines_count >= BLOAT_LINE_THRESHOLD)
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


def handle_baseline_refresh(cwd: Path, state_path: Path) -> dict[str, Any]:
    """Фиксирует исходные временные и грязные файлы на старте сессии или хода."""
    state = load_state(state_path)
    cleanup_turn_snapshots(state_path, state)

    cur_tmp_files = [str(p) for p in discover_temp_tests(cwd)]
    cur_tmp_dirs = [str(p) for p in discover_temp_dirs(cwd)]
    dirty = discover_dirty_files(cwd)

    fresh = empty_state()
    fresh["baseline_established"] = True
    fresh["baseline_tmp_files"] = sorted(set(state.get("baseline_tmp_files", [])) | set(cur_tmp_files))
    fresh["baseline_tmp_dirs"] = sorted(set(state.get("baseline_tmp_dirs", [])) | set(cur_tmp_dirs))
    fresh["baseline_dirty_files"] = dirty
    save_state(state_path, fresh)
    return {}


def handle_pre_tool_use(payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Фиксирует состояние до запуска shell или редактирования файла."""
    tool_name = extract_tool_name(payload)
    state = load_state(state_path)

    if is_shell_tool(tool_name):
        cur_tmp_files = [str(p) for p in discover_temp_tests(cwd)]
        cur_tmp_dirs = [str(p) for p in discover_temp_dirs(cwd)]
        agent_files = set(state.get("agent_tmp_files", []))
        agent_dirs = set(state.get("agent_tmp_dirs", []))
        base_files = set(state.get("baseline_tmp_files", []))
        base_dirs = set(state.get("baseline_tmp_dirs", []))

        # Все временные файлы, уже существовавшие до shell и не созданные агентом,
        # относим к исходному состоянию пользователя.
        base_files.update(f for f in cur_tmp_files if f not in agent_files)
        base_dirs.update(d for d in cur_tmp_dirs if d not in agent_dirs)

        state["baseline_established"] = True
        state["baseline_tmp_files"] = sorted(base_files)
        state["baseline_tmp_dirs"] = sorted(base_dirs)
        state["shell_pre_tmp_files"] = sorted(cur_tmp_files)
        state["shell_pre_tmp_dirs"] = sorted(cur_tmp_dirs)
        save_state(state_path, state)
        return {}

    targets = extract_target_files(payload, cwd, require_existing=False)
    if not targets:
        return {}

    file_baselines: dict[str, Any] = dict(state.get("file_baselines", {}))
    base_files = set(state.get("baseline_tmp_files", []))
    base_dirs = set(state.get("baseline_tmp_dirs", []))
    agent_files = set(state.get("agent_tmp_files", []))
    agent_dirs = set(state.get("agent_tmp_dirs", []))
    updated = False

    for path in targets:
        key = str(path)
        if key not in file_baselines:
            if path.is_file():
                snap = write_snapshot(state_path, path)
                file_baselines[key] = {"existed": True, "snapshot": snap}
                if is_temp_test_path(path, cwd) and key not in agent_files:
                    base_files.add(key)
            else:
                file_baselines[key] = {"existed": False, "snapshot": None}
                if is_temp_test_path(path, cwd):
                    tmp_dir = find_temp_test_dir(path, cwd)
                    if tmp_dir is not None:
                        dkey = str(tmp_dir)
                        if tmp_dir.is_dir():
                            if dkey not in agent_dirs:
                                base_dirs.add(dkey)
                        else:
                            agent_dirs.add(dkey)
            updated = True

    if updated:
        state["file_baselines"] = file_baselines
        state["baseline_tmp_files"] = sorted(base_files)
        state["baseline_tmp_dirs"] = sorted(base_dirs)
        state["agent_tmp_dirs"] = sorted(agent_dirs)
        save_state(state_path, state)
    return {}


def handle_post_tool_use(
    host: str,
    payload: dict[str, Any],
    cwd: Path,
    state_path: Path,
) -> dict[str, Any]:
    """Отслеживает временные тесты текущей задачи и проверяет постоянные тесты."""
    if payload.get("error") or payload.get("tool_error"):
        return {}

    tool_name = extract_tool_name(payload)
    state = load_state(state_path)

    if is_shell_tool(tool_name):
        state["had_shell_tool"] = True
        post_files = {str(p) for p in discover_temp_tests(cwd)}
        post_dirs = {str(p) for p in discover_temp_dirs(cwd)}

        pre_files = state.get("shell_pre_tmp_files")
        pre_dirs = state.get("shell_pre_tmp_dirs")
        base_files = set(state.get("baseline_tmp_files", []))
        base_dirs = set(state.get("baseline_tmp_dirs", []))
        agent_files = set(state.get("agent_tmp_files", []))
        agent_dirs = set(state.get("agent_tmp_dirs", []))

        if pre_files is not None:
            created_files = post_files - set(pre_files)
            created_dirs = post_dirs - set(pre_dirs or [])
        elif state.get("baseline_established"):
            created_files = post_files - base_files
            created_dirs = post_dirs - base_dirs
        else:
            created_files = set()
            created_dirs = set()

        agent_files.update(f for f in created_files if f not in base_files)
        agent_dirs.update(d for d in created_dirs if d not in base_dirs)
        agent_files = {f for f in agent_files if Path(f).is_file()}

        state["agent_tmp_files"] = sorted(agent_files)
        state["agent_tmp_dirs"] = sorted(agent_dirs)
        state["shell_pre_tmp_files"] = None
        state["shell_pre_tmp_dirs"] = None
        state["stop_blocked"] = False
        save_state(state_path, state)
        return {}

    files = extract_target_files(payload, cwd, require_existing=True)
    if not files:
        return {}

    touched_tests = set(state["touched_tests"])
    agent_tmp_files = set(state["agent_tmp_files"])
    agent_tmp_dirs = set(state["agent_tmp_dirs"])
    base_tmp_files = set(state["baseline_tmp_files"])
    base_tmp_dirs = set(state["baseline_tmp_dirs"])
    file_baselines = state.get("file_baselines", {})
    baseline_dirty = set(state.get("baseline_dirty_files", []))
    pending_msgs = list(state["pending_msgs"])
    nudged_bloat: dict[str, Any] = dict(state["nudged_bloat"])

    hard_issues: list[str] = []
    warnings: list[str] = []
    bloat_notes: list[str] = []

    for path in files:
        key = str(path)
        if is_temp_test_path(path, cwd):
            if key not in base_tmp_files:
                agent_tmp_files.add(key)
                tmp_dir = find_temp_test_dir(path, cwd)
                if tmp_dir is not None and str(tmp_dir) not in base_tmp_dirs:
                    agent_tmp_dirs.add(str(tmp_dir))
            continue

        report = inspect_permanent_test(
            path,
            cwd,
            file_baselines=file_baselines,
            baseline_dirty=baseline_dirty,
        )
        file_hard = report["hard"]
        file_warnings = report["warnings"]
        if file_hard:
            touched_tests.add(key)
            hard_issues.extend(file_hard)
        else:
            touched_tests.discard(key)
        warnings.extend(file_warnings)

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
    state["agent_tmp_files"] = sorted(agent_tmp_files)
    state["agent_tmp_dirs"] = sorted(agent_tmp_dirs)
    state["nudged_bloat"] = nudged_bloat
    state["stop_blocked"] = False

    if not hard_issues and not warnings and not bloat_notes:
        save_state(state_path, state)
        return {}

    message = format_post_message(hard_issues, warnings, bloat_notes)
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


def handle_pre_invocation(host: str, payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Обновляет базу в начале хода или передает в AGY накопленные замечания по тестам."""
    if host != "agy":
        return {}

    if payload.get("invocationNum") == 0:
        return handle_baseline_refresh(cwd, state_path)

    if not state_path.is_file():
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
    """Проверяет на Stop временные тесты текущей задачи и жесткие дефекты постоянных тестов."""
    clean = empty_response(host, "stop")
    state = load_state(state_path)

    if host == "agy":
        reason = payload.get("terminationReason")
        if payload.get("continuationActive"):
            save_state(state_path, reset_turn_state(state_path, state))
            return clean
        if reason not in (None, "", "NO_TOOL_CALL"):
            return clean
    else:
        if payload.get("stop_hook_active"):
            save_state(state_path, reset_turn_state(state_path, state))
            return clean

    if state.get("stop_blocked"):
        save_state(state_path, reset_turn_state(state_path, state))
        return clean

    baseline_established = bool(state.get("baseline_established", False))
    base_tmp_files = set(state.get("baseline_tmp_files", []))
    base_tmp_dirs = set(state.get("baseline_tmp_dirs", []))
    baseline_dirty = set(state.get("baseline_dirty_files", []))
    file_baselines = dict(state.get("file_baselines", {}))
    tracked_tests = [Path(p) for p in state.get("touched_tests", [])]
    tracked_tmp_files = [Path(p) for p in state.get("agent_tmp_files", [])]
    tracked_tmp_dirs = [Path(p) for p in state.get("agent_tmp_dirs", [])]
    had_shell = bool(state.get("had_shell_tool", False))

    temp_map: dict[str, Path] = {}
    for candidate in tracked_tmp_files:
        try:
            real = candidate.resolve()
        except OSError:
            continue
        key = str(real)
        if real.is_file() and is_temp_test_path(real, cwd) and key not in base_tmp_files:
            temp_map[key] = real

    if baseline_established and had_shell:
        for candidate in discover_temp_tests(cwd):
            key = str(candidate)
            if key not in base_tmp_files:
                temp_map[key] = candidate

    remaining_tmp_files = [temp_map[key] for key in sorted(temp_map)]

    empty_tmp_dirs = [
        directory
        for directory in sorted(set(tracked_tmp_dirs))
        if str(directory) not in base_tmp_dirs and is_empty_dir(directory)
    ]

    hard_issues: list[str] = []
    for test_path in tracked_tests:
        if test_path.is_file():
            hard_issues.extend(
                inspect_permanent_test(
                    test_path,
                    cwd,
                    file_baselines=file_baselines,
                    baseline_dirty=baseline_dirty,
                )["hard"]
            )

    will_block = bool(remaining_tmp_files or empty_tmp_dirs or hard_issues)
    # Очистка сразу после проверки страхует от повторной блокировки, даже если хост
    # не выставит continuationActive или stop_hook_active.
    save_state(state_path, reset_turn_state(state_path, state, stop_blocked=will_block))

    if will_block:
        message = format_stop_message(remaining_tmp_files, empty_tmp_dirs, hard_issues, cwd)
        if host == "agy":
            return {"decision": "continue", "reason": message}
        return {"decision": "block", "reason": message}

    # Если база не фиксировалась и агент не создавал файлы сам, не требуем удалять
    # потенциально пользовательские временные файлы, ограничиваясь мягким предупреждением.
    if not baseline_established and not tracked_tests and not tracked_tmp_files and not had_shell:
        unknown_tmp = [p for p in discover_temp_tests(cwd) if str(p) not in base_tmp_files]
        if unknown_tmp and host != "agy":
            return {"systemMessage": format_unknown_origin_warning(unknown_tmp, cwd)}

    return clean


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Разбирает аргументы командной строки хука."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--host", choices=("agy", "codex", "claude"))
    parser.add_argument(
        "--event",
        choices=(
            "session-start",
            "user-prompt-submit",
            "pre-tool-use",
            "post-tool-use",
            "pre-invocation",
            "stop",
        ),
    )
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

        if event in ("session-start", "user-prompt-submit"):
            result = handle_baseline_refresh(cwd, state_path)
        elif event == "pre-tool-use":
            result = handle_pre_tool_use(payload, cwd, state_path)
        elif event == "post-tool-use":
            result = handle_post_tool_use(host, payload, cwd, state_path)
        elif event == "pre-invocation":
            result = handle_pre_invocation(host, payload, cwd, state_path)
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
