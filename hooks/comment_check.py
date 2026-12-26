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

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "clean-comments" / "scripts"
NORMALIZE_SCRIPT = SCRIPTS_DIR / "normalize_chars.py"

sys.path.insert(0, str(SCRIPTS_DIR))
import _common  # noqa: E402
import scan_comments  # noqa: E402

MAX_ISSUES = 20
MAX_SNAPSHOT_BYTES = 1_048_576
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


def empty_state() -> dict[str, Any]:
    """Возвращает пустую структуру состояния сессии."""
    return {
        "baseline_untracked": [],
        "baseline_dirty": [],
        "baselines": {},
        "touched": [],
        "pending_errors": {},
        "pending_warnings": {},
        "pending_norm": [],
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

    def str_list(key: str) -> list[str]:
        val = data.get(key)
        return [p for p in val if isinstance(p, str)] if isinstance(val, list) else []

    pending_errors = data.get("pending_errors")
    if not isinstance(pending_errors, dict):
        legacy = data.get("pending")
        pending_errors = legacy if isinstance(legacy, dict) else {}

    pending_warnings = data.get("pending_warnings")
    baselines = data.get("baselines")
    return {
        "baseline_untracked": str_list("baseline_untracked"),
        "baseline_dirty": str_list("baseline_dirty"),
        "baselines": baselines if isinstance(baselines, dict) else {},
        "touched": str_list("touched"),
        "pending_errors": pending_errors,
        "pending_warnings": pending_warnings if isinstance(pending_warnings, dict) else {},
        "pending_norm": str_list("pending_norm"),
        "stop_blocked": bool(data.get("stop_blocked", False)),
    }


def cleanup_turn_snapshots(state_path: Path, state: dict[str, Any]) -> None:
    """Удаляет временные снимки файлов, созданные в текущем ходе."""
    baselines = state.get("baselines")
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
    """Очищает данные хода, сохраняя базовый список файлов сессии."""
    cleanup_turn_snapshots(state_path, state)
    return {
        "baseline_untracked": list(state.get("baseline_untracked", [])),
        "baseline_dirty": list(state.get("baseline_dirty", [])),
        "baselines": {},
        "touched": [],
        "pending_errors": {},
        "pending_warnings": {},
        "pending_norm": [],
        "stop_blocked": stop_blocked,
    }


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Атомарно сохраняет состояние сессии и подчищает устаревшие файлы."""
    has_data = any(
        state.get(key)
        for key in (
            "baseline_untracked",
            "baseline_dirty",
            "baselines",
            "touched",
            "pending_errors",
            "pending_warnings",
            "pending_norm",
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
            "baseline_untracked": state.get("baseline_untracked", []),
            "baseline_dirty": state.get("baseline_dirty", []),
            "baselines": state.get("baselines", {}),
            "touched": state.get("touched", []),
            "pending_errors": state.get("pending_errors", {}),
            "pending_warnings": state.get("pending_warnings", {}),
            "pending_norm": state.get("pending_norm", []),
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
        for pattern in ("comment-check-*.json", "comment-check-*.snap"):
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


def extract_py_paths(payload: dict[str, Any], cwd: Path, *, require_existing: bool) -> list[Path]:
    """Возвращает уникальные .py файлы из аргументов или вывода тула."""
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
        if real.suffix != ".py":
            continue
        if _common.SKIP_PARTS.intersection(real.parts):
            continue
        if require_existing and not _common.usable(real):
            continue
        key = str(real)
        if key not in seen:
            seen.add(key)
            resolved.append(real)
    return resolved


def display_path(path: Path, cwd: Path) -> str:
    """Форматирует путь относительно cwd, если файл лежит внутри проекта."""
    try:
        return str(path.resolve().relative_to(cwd.resolve()))
    except (ValueError, OSError):
        return str(path)


def discover_git_py_status(cwd: Path) -> tuple[list[str], list[str]]:
    """Находит неотслеживаемые и уже измененные .py файлы в git status."""
    untracked: list[str] = []
    dirty: list[str] = []
    try:
        inside = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if inside.returncode != 0:
            return untracked, dirty
        repo_root = Path(inside.stdout.strip())
        status = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain", "--untracked-files=all"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if status.returncode != 0:
            return untracked, dirty
    except (OSError, subprocess.SubprocessError):
        return untracked, dirty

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
        if candidate.suffix != ".py":
            continue
        try:
            real = candidate.resolve()
        except OSError:
            continue
        if not real.is_file():
            continue
        if code == "??":
            untracked.append(str(real))
        else:
            dirty.append(str(real))
    return sorted(set(untracked)), sorted(set(dirty))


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


def diff_changed_lines(old_text: str, new_text: str) -> set[int]:
    """Возвращает 1-based номера строк, добавленных или измененных относительно снимка."""
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    changed: set[int] = set()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            changed.update(range(j1 + 1, j2 + 1))
    return changed


def write_snapshot(state_path: Path, target: Path) -> str | None:
    """Сохраняет копию файла до правки агента, если файл не превышает лимит размера."""
    try:
        if target.stat().st_size > MAX_SNAPSHOT_BYTES:
            return None
        content = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None

    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        file_digest = hashlib.sha256(str(target).encode("utf-8", errors="ignore")).hexdigest()[:12]
        snap = state_path.parent / f"{state_path.stem}-{file_digest}.snap"
        snap.write_text(content, encoding="utf-8")
        return str(snap)
    except OSError:
        return None


def resolve_changed_lines(
    path: Path,
    baselines: dict[str, Any],
    baseline_untracked: set[str],
    baseline_dirty: set[str],
) -> tuple[set[int] | None, bool]:
    """Определяет строки, измененные агентом, и флаг неопределенного происхождения."""
    key = str(path)
    entry = baselines.get(key)
    if isinstance(entry, dict):
        if not entry.get("existed"):
            return None, False
        snap_path = entry.get("snapshot")
        if isinstance(snap_path, str) and Path(snap_path).is_file():
            try:
                old_text = Path(snap_path).read_text(encoding="utf-8")
                new_text = path.read_text(encoding="utf-8")
                return diff_changed_lines(old_text, new_text), False
            except (OSError, UnicodeDecodeError):
                pass

    changed = changed_lines_in_git(path)
    if changed is None and key in baseline_untracked:
        return None, True
    if changed is not None and key in baseline_dirty:
        return changed, True
    return changed, False


def scan_files(
    paths: list[Path],
    cwd: Path,
    baselines: dict[str, Any] | None = None,
    baseline_untracked: set[str] | None = None,
    baseline_dirty: set[str] | None = None,
) -> tuple[dict[str, list[str]], dict[str, list[str]], set[str]]:
    """Сканирует файлы, разделяя ошибки и предупреждения только в строках агента."""
    errors_by_file: dict[str, list[str]] = {}
    warnings_by_file: dict[str, list[str]] = {}
    safe_for_normalize: set[str] = set()

    baselines = baselines or {}
    baseline_untracked = baseline_untracked or set()
    baseline_dirty = baseline_dirty or set()

    for path in paths:
        if not _common.usable(path):
            continue
        findings = scan_comments.scan_file(path)
        if not findings:
            continue

        changed, origin_uncertain = resolve_changed_lines(
            path, baselines, baseline_untracked, baseline_dirty
        )
        if changed is not None:
            filtered = [item for item in findings if item.lineno in changed]
        else:
            filtered = list(findings)

        if not filtered:
            continue

        key = str(path)
        short = display_path(path, cwd)
        file_errors: list[str] = []
        file_warnings: list[str] = []

        for item in filtered:
            text = f"{short}:{item.lineno}  {item.message}"
            if origin_uncertain:
                file_warnings.append(
                    f"{text} (файл уже имел незакоммиченные правки до начала задачи)"
                )
            elif item.severity == "warning":
                suffix = " (публичная документация или API-схема)" if item.public_doc else ""
                file_warnings.append(f"{text}{suffix}")
            else:
                file_errors.append(text)

        if file_errors:
            errors_by_file[key] = file_errors
        if file_warnings:
            warnings_by_file[key] = file_warnings

        # normalize_chars.py правит весь файл, поэтому предлагаем его только когда
        # неудобные символы есть в ошибках диффа и не затрагивают чужие строки и public docs.
        has_error_awkward = any(
            item.awkward and item.severity == "error" and not item.public_doc
            for item in filtered
        )
        untouched_awkward = any(
            item.awkward and item not in filtered for item in findings
        )
        public_doc_awkward = any(
            item.awkward and item.public_doc for item in findings
        )
        if has_error_awkward and not untouched_awkward and not public_doc_awkward and not origin_uncertain:
            safe_for_normalize.add(key)

    return errors_by_file, warnings_by_file, safe_for_normalize


def format_message(
    errors_by_file: dict[str, list[str]],
    warnings_by_file: dict[str, list[str]],
    cwd: Path,
    *,
    is_stop: bool,
    safe_for_normalize: set[str] | None = None,
) -> str:
    """Собирает сообщение для агента с разделением нарушений и предупреждений."""
    all_errors = [item for items in errors_by_file.values() for item in items]
    all_warnings = [item for items in warnings_by_file.values() for item in items]
    lines: list[str] = []

    if all_errors:
        header = (
            "[comment-check] Перед завершением поправь нарушения стиля комментариев и докстрингов:"
            if is_stop
            else "[comment-check] Найдены нарушения стиля комментариев и докстрингов:"
        )
        lines.append(header)
        shown = all_errors[:MAX_ISSUES]
        lines.extend(f"- {item}" for item in shown)
        if len(all_errors) > len(shown):
            lines.append(f"- ... и еще {len(all_errors) - len(shown)}")

        normalizable = [
            p for p, items in errors_by_file.items()
            if any("символы:" in item for item in items)
            and (safe_for_normalize is None or p in safe_for_normalize)
        ]
        if normalizable and NORMALIZE_SCRIPT.is_file():
            files_arg = " ".join(f'"{display_path(Path(p), cwd)}"' for p in normalizable)
            lines.append(
                f'Символы можно починить автоматически: python3 "{NORMALIZE_SCRIPT}" --write {files_arg}'
            )

    if all_warnings and not is_stop:
        if lines:
            lines.append("Предупреждения (не блокируют завершение, проверь по правилам проекта):")
        else:
            lines.append(
                "[comment-check] Предупреждения стиля комментариев (не блокируют завершение):"
            )
        shown_w = all_warnings[:MAX_ISSUES]
        lines.extend(f"- {item}" for item in shown_w)
        if len(all_warnings) > len(shown_w):
            lines.append(f"- ... и еще {len(all_warnings) - len(shown_w)}")

    if all_errors:
        lines.append(
            "Поправь нарушения по правилам comment-style (третье лицо, без ';' и прозаических ':', "
            'только клавиатурные символы, без "е" с точками). Требования линтера и публичной '
            "документации имеют приоритет."
        )
    else:
        lines.append(
            "Если конструкция требуется линтером, документацией проекта или относится к правкам "
            "пользователя, оставь ее без изменений."
        )
    return "\n".join(lines)


def handle_baseline_refresh(cwd: Path, state_path: Path) -> dict[str, Any]:
    """Фиксирует исходный список незакоммиченных .py файлов и очищает состояние прошлого хода."""
    state = load_state(state_path)
    cleanup_turn_snapshots(state_path, state)
    untracked, dirty = discover_git_py_status(cwd)
    fresh = empty_state()
    fresh["baseline_untracked"] = untracked
    fresh["baseline_dirty"] = dirty
    save_state(state_path, fresh)
    return {}


def handle_pre_tool_use(payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Сохраняет снимок .py файлов до первого изменения агентом в этом ходе."""
    targets = extract_py_paths(payload, cwd, require_existing=False)
    if not targets:
        return {}

    state = load_state(state_path)
    baselines: dict[str, Any] = dict(state.get("baselines", {}))
    updated = False

    for path in targets:
        key = str(path)
        if key in baselines:
            continue
        if path.is_file():
            snap = write_snapshot(state_path, path)
            baselines[key] = {"existed": True, "snapshot": snap}
        else:
            baselines[key] = {"existed": False, "snapshot": None}
        updated = True

    if updated:
        state["baselines"] = baselines
        save_state(state_path, state)
    return {}


def handle_post_tool_use(host: str, payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Проверяет отредактированные .py файлы и обновляет состояние сессии."""
    if payload.get("error") or payload.get("tool_error"):
        return {}

    py_files = extract_py_paths(payload, cwd, require_existing=True)
    if not py_files:
        return {}

    state = load_state(state_path)
    errors_by_file, warnings_by_file, safe_for_normalize = scan_files(
        py_files,
        cwd,
        baselines=state.get("baselines"),
        baseline_untracked=set(state.get("baseline_untracked", [])),
        baseline_dirty=set(state.get("baseline_dirty", [])),
    )

    touched = set(state["touched"])
    pending_errors: dict[str, list[str]] = dict(state["pending_errors"])
    pending_warnings: dict[str, list[str]] = dict(state["pending_warnings"])
    pending_norm = set(state.get("pending_norm", []))

    for path in py_files:
        key = str(path)
        if key in errors_by_file:
            touched.add(key)
        else:
            touched.discard(key)

        if host == "agy":
            if key in errors_by_file:
                pending_errors[key] = errors_by_file[key]
            else:
                pending_errors.pop(key, None)

            if key in warnings_by_file:
                pending_warnings[key] = warnings_by_file[key]
            else:
                pending_warnings.pop(key, None)

            if key in safe_for_normalize:
                pending_norm.add(key)
            else:
                pending_norm.discard(key)

    state["touched"] = sorted(touched)
    state["pending_errors"] = pending_errors
    state["pending_warnings"] = pending_warnings
    state["pending_norm"] = sorted(pending_norm)
    state["stop_blocked"] = False
    save_state(state_path, state)

    if not errors_by_file and not warnings_by_file:
        return {}

    # В AGY PostToolUse не поддерживает additionalContext, поэтому замечания
    # отдает PreInvocation сразу перед следующим вызовом модели.
    if host == "agy":
        return {}

    message = format_message(
        errors_by_file,
        warnings_by_file,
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


def handle_pre_invocation(host: str, payload: dict[str, Any], cwd: Path, state_path: Path) -> dict[str, Any]:
    """Обновляет базу в начале хода или передает в AGY накопленные замечания."""
    if host != "agy":
        return {}

    if payload.get("invocationNum") == 0:
        return handle_baseline_refresh(cwd, state_path)

    if not state_path.is_file():
        return {}

    state = load_state(state_path)
    pending_errors = state.get("pending_errors") or {}
    pending_warnings = state.get("pending_warnings") or {}
    if not pending_errors and not pending_warnings:
        return {}

    pending_norm = set(state.get("pending_norm", []))
    state["pending_errors"] = {}
    state["pending_warnings"] = {}
    state["pending_norm"] = []
    save_state(state_path, state)

    message = format_message(
        pending_errors,
        pending_warnings,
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
    """Проверяет затронутые .py файлы на Stop и блокирует завершение только при ошибках."""
    clean = empty_response(host, "stop")

    if not state_path.is_file():
        return clean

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

    touched = [Path(p) for p in state.get("touched", [])]
    if not touched:
        save_state(state_path, reset_turn_state(state_path, state))
        return clean

    errors_by_file, warnings_by_file, safe_for_normalize = scan_files(
        touched,
        cwd,
        baselines=state.get("baselines"),
        baseline_untracked=set(state.get("baseline_untracked", [])),
        baseline_dirty=set(state.get("baseline_dirty", [])),
    )

    # Очистка сразу после проверки страхует от повторной блокировки, даже если
    # хост не выставит continuationActive или stop_hook_active.
    save_state(
        state_path,
        reset_turn_state(state_path, state, stop_blocked=bool(errors_by_file)),
    )

    if not errors_by_file:
        return clean

    message = format_message(
        errors_by_file,
        warnings_by_file,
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
