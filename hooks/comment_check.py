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

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "clean-comments" / "scripts"
NORMALIZE_SCRIPT = SCRIPTS_DIR / "normalize_chars.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import _common  # noqa: E402
import scan_comments  # noqa: E402

MAX_ISSUES = 20
STATE_TTL_SECONDS = 24 * 60 * 60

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
PATCH_SUMMARY_RE = re.compile(r"^[AM]\s+(.+\.py)\s*$", re.MULTILINE)
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
ISSUE_LINE_RE = re.compile(r"^(\d+)\s+")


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
        base = Path(tempfile.gettempdir()) / "binido-comment-hook"

    session_key = str(
        payload.get("conversationId")
        or payload.get("session_id")
        or payload.get("thread_id")
        or cwd
    )
    digest = hashlib.sha256(session_key.encode("utf-8", errors="ignore")).hexdigest()[:16]
    return base / f"comment-check-{digest}.json"


def load_state(path: Path) -> dict[str, Any]:
    """Читает состояние сессии, возвращая пустую структуру при ошибке."""
    if not path.is_file():
        return {"touched": [], "pending": {}, "pending_norm": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"touched": [], "pending": {}, "pending_norm": []}
    if not isinstance(data, dict):
        return {"touched": [], "pending": {}, "pending_norm": []}
    touched = data.get("touched")
    pending = data.get("pending")
    pending_norm = data.get("pending_norm")
    return {
        "touched": [p for p in touched if isinstance(p, str)] if isinstance(touched, list) else [],
        "pending": pending if isinstance(pending, dict) else {},
        "pending_norm": (
            [p for p in pending_norm if isinstance(p, str)]
            if isinstance(pending_norm, list)
            else []
        ),
    }


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Атомарно сохраняет состояние сессии и подчищает устаревшие файлы."""
    if not state.get("touched") and not state.get("pending"):
        try:
            path.unlink()
        except OSError:
            pass
        return

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": int(time.time()),
            "touched": state.get("touched", []),
            "pending": state.get("pending", {}),
            "pending_norm": state.get("pending_norm", []),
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
        for entry in directory.glob("comment-check-*.json"):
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


def extract_edited_py_files(payload: dict[str, Any], cwd: Path) -> list[Path]:
    """Возвращает уникальные .py файлы, измененные текущим вызовом тула."""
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
        if real.suffix != ".py" or not _common.usable(real):
            continue
        key = str(real)
        if key not in seen:
            seen.add(key)
            resolved.append(real)
    return resolved


def display_path(path: Path, cwd: Path) -> str:
    """Форматирует путь относительно cwd, если файл лежит внутри проекта."""
    try:
        return str(path.relative_to(cwd.resolve()))
    except (ValueError, OSError):
        return str(path)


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


def issue_line_number(issue: str, path_prefix: str) -> int | None:
    """Извлекает номер строки из формата сообщения scan_comments.report."""
    if not issue.startswith(path_prefix):
        return None
    match = ISSUE_LINE_RE.match(issue[len(path_prefix):])
    return int(match.group(1)) if match else None


def scan_files(paths: list[Path], cwd: Path) -> tuple[dict[str, list[str]], set[str]]:
    """Сканирует файлы, отсекая в tracked git-файлах нарушения вне текущего diff."""
    results: dict[str, list[str]] = {}
    safe_for_normalize: set[str] = set()
    for path in paths:
        if not _common.usable(path):
            continue
        raw_issues = scan_comments.report(path)
        if not raw_issues:
            continue

        prefix = f"{path}:"
        changed = changed_lines_in_git(path)
        if changed is not None:
            filtered = [
                item for item in raw_issues
                if issue_line_number(item, prefix) in changed
            ]
        else:
            filtered = raw_issues

        if not filtered:
            continue

        # normalize_chars.py правит весь файл, поэтому предлагаем его только если
        # за пределами текущего diff нет чужих неудобных символов.
        untouched_awkward = any(
            "символы:" in item and item not in filtered for item in raw_issues
        )
        if not untouched_awkward:
            safe_for_normalize.add(str(path))

        short = f"{display_path(path, cwd)}:"
        formatted = [
            short + item[len(prefix):] if item.startswith(prefix) else item
            for item in filtered
        ]
        results[str(path)] = formatted
    return results, safe_for_normalize


def format_message(
    issues_by_file: dict[str, list[str]],
    cwd: Path,
    *,
    is_stop: bool,
    safe_for_normalize: set[str] | None = None,
) -> str:
    """Собирает краткое сообщение для агента с найденными нарушениями."""
    all_issues: list[str] = []
    for issues in issues_by_file.values():
        all_issues.extend(issues)

    shown = all_issues[:MAX_ISSUES]
    hidden = len(all_issues) - len(shown)

    header = (
        "[comment-check] Перед завершением поправь нарушения стиля комментариев и докстрингов:"
        if is_stop
        else "[comment-check] Найдены нарушения стиля комментариев и докстрингов:"
    )
    lines = [header]
    lines.extend(f"- {item}" for item in shown)
    if hidden > 0:
        lines.append(f"- ... и еще {hidden}")

    normalizable = [
        p for p, items in issues_by_file.items()
        if any("символы:" in item for item in items)
        and (safe_for_normalize is None or p in safe_for_normalize)
    ]
    if normalizable and NORMALIZE_SCRIPT.is_file():
        files_arg = " ".join(f'"{display_path(Path(p), cwd)}"' for p in normalizable)
        lines.append(
            f'Символы можно починить автоматически: python3 "{NORMALIZE_SCRIPT}" --write {files_arg}'
        )
    lines.append(
        "Остальное поправь по правилам comment-style (третье лицо, без шапок модулей, "
        'без ";" и прозаических ":", только клавиатурные символы, без "е" с точками).'
    )
    return "\n".join(lines)


def handle_post_tool_use(host: str, payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Проверяет отредактированные .py файлы и обновляет состояние сессии."""
    if payload.get("error") or payload.get("tool_error"):
        return {}

    py_files = extract_edited_py_files(payload, cwd)
    if not py_files:
        return {}

    issues_by_file, safe_for_normalize = scan_files(py_files, cwd)
    state = load_state(state_path)
    touched = set(state["touched"])
    pending: dict[str, list[str]] = dict(state["pending"])
    pending_norm = set(state.get("pending_norm", []))

    for path in py_files:
        key = str(path)
        if key in issues_by_file:
            touched.add(key)
            if host == "agy":
                pending[key] = issues_by_file[key]
                if key in safe_for_normalize:
                    pending_norm.add(key)
                else:
                    pending_norm.discard(key)
        else:
            touched.discard(key)
            pending.pop(key, None)
            pending_norm.discard(key)

    state["touched"] = sorted(touched)
    state["pending"] = pending
    state["pending_norm"] = sorted(pending_norm)
    save_state(state_path, state)

    if not issues_by_file:
        return {}

    # В AGY PostToolUse не поддерживает additionalContext, поэтому замечания
    # отдает PreInvocation сразу перед следующим вызовом модели.
    if host == "agy":
        return {}

    message = format_message(
        issues_by_file,
        cwd,
        is_stop=False,
        safe_for_normalize=safe_for_normalize,
    )
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": message,
        }
    }


def handle_pre_invocation(host: str, cwd: Path, state_path: Path) -> dict[str, Any]:
    """Передает в AGY накопленные после PostToolUse нарушения перед вызовом модели."""
    if host != "agy" or not state_path.is_file():
        return {}

    state = load_state(state_path)
    pending = state.get("pending") or {}
    if not pending:
        return {}

    pending_norm = set(state.get("pending_norm", []))
    state["pending"] = {}
    state["pending_norm"] = []
    save_state(state_path, state)

    message = format_message(
        pending,
        cwd,
        is_stop=False,
        safe_for_normalize=pending_norm,
    )
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": message,
                }
            }
        ]
    }


def handle_stop(host: str, payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Проверяет затронутые .py файлы на Stop и блокирует завершение не больше одного раза."""
    clean = empty_response(host, "stop")

    if host == "agy":
        reason = payload.get("terminationReason")
        if payload.get("continuationActive"):
            save_state(state_path, {"touched": [], "pending": {}, "pending_norm": []})
            return clean
        if reason not in (None, "", "NO_TOOL_CALL"):
            return clean
    else:
        if payload.get("stop_hook_active"):
            save_state(state_path, {"touched": [], "pending": {}, "pending_norm": []})
            return clean

    if not state_path.is_file():
        return clean

    state = load_state(state_path)
    touched = [Path(p) for p in state.get("touched", [])]
    # Очистка сразу после проверки страхует от повторной блокировки, даже если
    # хост не выставит continuationActive или stop_hook_active.
    save_state(state_path, {"touched": [], "pending": {}, "pending_norm": []})

    if not touched:
        return clean

    issues_by_file, safe_for_normalize = scan_files(touched, cwd)
    if not issues_by_file:
        return clean

    message = format_message(
        issues_by_file,
        cwd,
        is_stop=True,
        safe_for_normalize=safe_for_normalize,
    )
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

    if os.environ.get("COMMENT_HOOK_DISABLE") == "1":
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
            result = handle_pre_invocation(host, cwd, state_path)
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
