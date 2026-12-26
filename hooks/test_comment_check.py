#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK_SCRIPT = Path(__file__).resolve().with_name("comment_check.py")

BAD_PY = '''"""Шапка — модуля."""


def build() -> int:
    """Собрать значение; вернуть число: сразу."""
    # Тире — и «кавычки»
    return 1
'''

CLEAN_PY = '''def build() -> int:
    """Собирает значение и возвращает число."""
    # Обычный комментарий без лишних символов.
    return 1
'''


def run_hook(
    payload: dict,
    *,
    host: str | None = None,
    event: str | None = None,
    env_extra: dict[str, str] | None = None,
) -> dict:
    """Запускает comment_check.py с переданным JSON на stdin и разбирает stdout."""
    cmd = [sys.executable, str(HOOK_SCRIPT)]
    if host:
        cmd.extend(["--host", host])
    if event:
        cmd.extend(["--event", event])
    env = os.environ.copy()
    env.pop("COMMENT_HOOK_DISABLE", None)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        cmd,
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        env=env,
        check=True,
    )
    return json.loads(proc.stdout)


class CommentHookTests(unittest.TestCase):
    """Тесты хука проверки комментариев для AGY, Codex и Claude Code."""

    def test_agy_post_tool_use_delivers_via_pre_invocation_once(self) -> None:
        """В AGY нарушения после edit_file приходят в PreInvocation и не повторяются."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "sample.py"
            target.write_text(BAD_PY, encoding="utf-8")
            artifact = root / "artifacts"

            post = run_hook(
                {
                    "conversationId": "conv-1",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "hookEventName": "PostToolUse",
                    "toolCall": {"name": "edit_file", "args": {"Path": str(target)}},
                },
                host="agy",
                event="post-tool-use",
            )
            self.assertEqual(post, {})

            pre1 = run_hook(
                {
                    "conversationId": "conv-1",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "hookEventName": "PreInvocation",
                    "invocationNum": 1,
                },
                host="agy",
                event="pre-invocation",
            )
            msg = pre1["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("sample.py", msg)
            self.assertIn("шапка модуля", msg)
            self.assertIn("normalize_chars.py", msg)

            pre2 = run_hook(
                {
                    "conversationId": "conv-1",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "hookEventName": "PreInvocation",
                    "invocationNum": 2,
                },
                host="agy",
                event="pre-invocation",
            )
            self.assertEqual(pre2, {})

    def test_agy_stop_blocks_once_and_respects_continuation(self) -> None:
        """В AGY Stop блокирует завершение не больше одного раза за ход."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "sample.py"
            target.write_text(BAD_PY, encoding="utf-8")
            artifact = root / "artifacts"

            run_hook(
                {
                    "conversationId": "conv-2",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "toolCall": {"name": "write_file", "args": {"Path": str(target)}},
                },
                host="agy",
                event="post-tool-use",
            )

            stop1 = run_hook(
                {
                    "conversationId": "conv-2",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "terminationReason": "NO_TOOL_CALL",
                    "continuationActive": False,
                },
                host="agy",
                event="stop",
            )
            self.assertEqual(stop1["decision"], "continue")
            self.assertIn("sample.py", stop1["reason"])

            stop2 = run_hook(
                {
                    "conversationId": "conv-2",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "terminationReason": "NO_TOOL_CALL",
                    "continuationActive": True,
                },
                host="agy",
                event="stop",
            )
            self.assertEqual(stop2, {"decision": ""})

    def test_agy_stop_skips_user_canceled(self) -> None:
        """В AGY Stop не блокирует остановку при отмене пользователем."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "sample.py"
            target.write_text(BAD_PY, encoding="utf-8")
            artifact = root / "artifacts"

            run_hook(
                {
                    "conversationId": "conv-cancel",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "toolCall": {"name": "edit_file", "args": {"Path": str(target)}},
                },
                host="agy",
                event="post-tool-use",
            )

            stop = run_hook(
                {
                    "conversationId": "conv-cancel",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "terminationReason": "USER_CANCELED",
                    "continuationActive": False,
                },
                host="agy",
                event="stop",
            )
            self.assertEqual(stop, {"decision": ""})

    def test_codex_apply_patch_and_stop_gate(self) -> None:
        """В Codex PostToolUse разбирает apply_patch и Stop блокирует один раз."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            target = root / "pkg" / "worker.py"
            target.parent.mkdir()
            target.write_text(BAD_PY, encoding="utf-8")

            patch_text = "*** Begin Patch\n*** Update File: pkg/worker.py\n@@\n*** End Patch\n"
            post = run_hook(
                {
                    "session_id": "sess-1",
                    "cwd": str(root),
                    "hook_event_name": "PostToolUse",
                    "tool_name": "apply_patch",
                    "tool_input": {"input": patch_text},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            ctx = post["hookSpecificOutput"]["additionalContext"]
            self.assertEqual(post["hookSpecificOutput"]["hookEventName"], "PostToolUse")
            self.assertIn("pkg/worker.py", ctx)
            self.assertIn("повелительное наклонение", ctx)

            stop1 = run_hook(
                {
                    "session_id": "sess-1",
                    "cwd": str(root),
                    "hook_event_name": "Stop",
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop1["decision"], "block")
            self.assertIn("pkg/worker.py", stop1["reason"])

            stop2 = run_hook(
                {
                    "session_id": "sess-1",
                    "cwd": str(root),
                    "hook_event_name": "Stop",
                    "stop_hook_active": True,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop2, {})

    def test_codex_stop_passes_after_file_fixed(self) -> None:
        """Stop пропускает завершение, если нарушения уже исправлены на диске."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            target = root / "clean_later.py"
            target.write_text(BAD_PY, encoding="utf-8")

            run_hook(
                {
                    "session_id": "sess-2",
                    "cwd": str(root),
                    "tool_name": "apply_patch",
                    "tool_input": "*** Add File: clean_later.py\n",
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )

            target.write_text(CLEAN_PY, encoding="utf-8")

            stop = run_hook(
                {
                    "session_id": "sess-2",
                    "cwd": str(root),
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop, {})

    def test_claude_edit_and_non_python_ignored(self) -> None:
        """Claude Edit возвращает контекст для .py и молчит на других расширениях."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            py_file = root / "mod.py"
            md_file = root / "notes.md"
            py_file.write_text(BAD_PY, encoding="utf-8")
            md_file.write_text("Текст — с «кавычками».\n", encoding="utf-8")

            res_md = run_hook(
                {
                    "session_id": "sess-3",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(md_file)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(res_md, {})

            res_py = run_hook(
                {
                    "session_id": "sess-3",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(py_file)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertIn("mod.py", res_py["hookSpecificOutput"]["additionalContext"])

    def test_disable_env_and_invalid_json_fail_open(self) -> None:
        """Флаг COMMENT_HOOK_DISABLE=1 и битый stdin не роняют хук."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "sample.py"
            target.write_text(BAD_PY, encoding="utf-8")

            disabled = run_hook(
                {
                    "session_id": "sess-off",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"COMMENT_HOOK_DISABLE": "1"},
            )
            self.assertEqual(disabled, {})

            proc = subprocess.run(
                [sys.executable, str(HOOK_SCRIPT), "--host", "agy", "--event", "stop"],
                input="{broken json",
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertEqual(json.loads(proc.stdout), {"decision": ""})

    def test_git_diff_ignores_untouched_legacy_violations(self) -> None:
        """В git-репозитории хук игнорирует старые нарушения вне текущего diff."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)

            legacy = root / "legacy.py"
            legacy.write_text(BAD_PY, encoding="utf-8")
            subprocess.run(["git", "add", "legacy.py"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "legacy"], cwd=root, check=True)

            # Добавляем чистую функцию в конец старого файла с нарушениями.
            legacy.write_text(BAD_PY + "\n\n" + CLEAN_PY, encoding="utf-8")

            res_clean_edit = run_hook(
                {
                    "session_id": "sess-git",
                    "cwd": str(root),
                    "tool_name": "apply_patch",
                    "tool_input": "*** Update File: legacy.py\n",
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(res_clean_edit, {})

            stop_clean = run_hook(
                {
                    "session_id": "sess-git",
                    "cwd": str(root),
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop_clean, {})

            # Теперь добавляем строку с нарушением в тот же старый файл.
            legacy.write_text(
                BAD_PY + "\n\n# Новое — тире в диффе\n" + CLEAN_PY,
                encoding="utf-8",
            )
            res_bad_edit = run_hook(
                {
                    "session_id": "sess-git",
                    "cwd": str(root),
                    "tool_name": "apply_patch",
                    "tool_input": "*** Update File: legacy.py\n",
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            ctx = res_bad_edit["hookSpecificOutput"]["additionalContext"]
            self.assertIn("legacy.py:10", ctx)
            self.assertNotIn("шапка модуля", ctx)
            # В старых строках есть неудобные символы, поэтому normalize_chars не предлагаем.
            self.assertNotIn("normalize_chars.py", ctx)

    def test_valid_docstrings_sections_lists_directives_and_nouns_pass(self) -> None:
        """Секции документации, списки, директивы, URL и существительные на -ть не дают ошибок."""
        valid_py = '''# -*- coding: utf-8 -*-

class OrderEntity:
    """Сущность заказа."""

    def path_info(self) -> str:
        """Путь к файлу заказа."""
        # Поддерживаемые форматы:
        # - json
        # - yaml
        # Продукты: 1. Яйцо 2. Молоко
        # Смотри https://example.com:8080/docs?a=1;b=2 и redis://localhost:6379/0
        # Пример {'ключ': 1}, EPSG:4326, text/plain; charset=utf-8, `a: b; c`, arr[:3]
        return "ok"  # pragma: no cover


def calc(amount: int) -> int:
    """Считает сумму.

    Пароль по ТЗ:
    - 8-72 символа
    - цифра

    Args:
        amount (int): Сумма в копейках.

    Returns:
        Итоговая сумма.

    Raises:
        ValueError: Если сумма отрицательная.

    Examples:
        >>> d = {"a": 1}; calc(2)
        4
    """
    # pyright: ignore[reportGeneralTypeIssues]
    # pylint: disable=unused-argument
    # fmt: off
    return amount * 2


def sphinx_style(authentication_token: str) -> str:
    """Строит заголовок авторизации.

    :param authentication_token: Токен доступа.
    :returns: Готовый заголовок.
    """
    return authentication_token
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            target = root / "valid_docs.py"
            target.write_text(valid_py, encoding="utf-8")

            post = run_hook(
                {
                    "session_id": "sess-valid-docs",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(post, {})

            stop = run_hook(
                {
                    "session_id": "sess-valid-docs",
                    "cwd": str(root),
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop, {})

    def test_module_docstring_respects_linter_config_and_avoids_false_stop_block(self) -> None:
        """Докстринг модуля учитывает конфиг линтера и без явного ignore не блокирует Stop."""
        cases = (
            (
                "ruff-requires-d100",
                '[tool.ruff.lint]\nselect = ["D"]\n',
                '"""Модуль интеграции с банком."""\n\nVALUE = 1\n',
                False,
                False,
            ),
            (
                "ruff-ignores-d100",
                '[tool.ruff.lint]\nignore = ["D100", "D104"]\n',
                '"""Модуль интеграции с банком."""\n\nVALUE = 1\n',
                True,
                True,
            ),
            (
                "no-config-advisory-only",
                None,
                '"""Модуль интеграции с банком."""\n\nVALUE = 1\n',
                True,
                False,
            ),
        )
        for case_id, pyproject_text, source, expect_post_msg, expect_stop_block in cases:
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                plugin_data = root / "plugin-data"
                if pyproject_text is not None:
                    (root / "pyproject.toml").write_text(pyproject_text, encoding="utf-8")
                target = root / "bank.py"
                target.write_text(source, encoding="utf-8")

                post = run_hook(
                    {
                        "session_id": f"sess-{case_id}",
                        "cwd": str(root),
                        "tool_name": "Write",
                        "tool_input": {"file_path": str(target)},
                    },
                    event="post-tool-use",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                if expect_post_msg:
                    self.assertIn("шапка модуля", post["hookSpecificOutput"]["additionalContext"])
                else:
                    self.assertEqual(post, {})

                stop = run_hook(
                    {
                        "session_id": f"sess-{case_id}",
                        "cwd": str(root),
                        "stop_hook_active": False,
                    },
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                if expect_stop_block:
                    self.assertEqual(stop.get("decision"), "block")
                else:
                    self.assertEqual(stop, {})

    def test_public_api_and_cli_docstrings_warn_without_blocking_or_normalizing(self) -> None:
        """Докстринги роутов и CLI-команд не блокируют Stop и не предлагают normalize_chars."""
        api_py = '''@router.get("/orders")
def list_orders() -> list[int]:
    """Отдаёт список заказов — описание для OpenAPI: кратко."""
    return []


@click.command()
def export_cli() -> None:
    """Выгружает «отчёт» для пользователя."""
    return None
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            target = root / "routes.py"
            target.write_text(api_py, encoding="utf-8")

            post = run_hook(
                {
                    "session_id": "sess-public-doc",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            ctx = post["hookSpecificOutput"]["additionalContext"]
            self.assertIn("Предупреждения", ctx)
            self.assertIn("API-схема", ctx)
            self.assertNotIn("normalize_chars.py", ctx)

            stop = run_hook(
                {
                    "session_id": "sess-public-doc",
                    "cwd": str(root),
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop, {})

    def test_pre_tool_use_snapshot_protects_uncommitted_and_untracked_user_edits(self) -> None:
        """PreToolUse снимок отделяет правки агента от незакоммиченных и неотслеживаемых строк пользователя."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)

            tracked = root / "tracked.py"
            tracked.write_text(CLEAN_PY, encoding="utf-8")
            subprocess.run(["git", "add", "tracked.py"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)

            # Пользователь сам внес незакоммиченную правку с нарушением и создал untracked файл.
            tracked.write_text("# Пользовательское — тире\n" + CLEAN_PY, encoding="utf-8")
            untracked = root / "user_new.py"
            untracked.write_text("# Неотслеживаемое — тире пользователя\nVALUE = 1\n", encoding="utf-8")

            for path in (tracked, untracked):
                pre = run_hook(
                    {
                        "session_id": "sess-user-prot",
                        "cwd": str(root),
                        "hook_event_name": "PreToolUse",
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(path)},
                    },
                    event="pre-tool-use",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertEqual(pre, {})

            # Агент дописывает чистые строки в оба файла.
            tracked.write_text(
                tracked.read_text(encoding="utf-8") + "\ndef helper() -> int:\n    return 2\n",
                encoding="utf-8",
            )
            untracked.write_text(
                untracked.read_text(encoding="utf-8") + "EXTRA = 2\n",
                encoding="utf-8",
            )

            for path in (tracked, untracked):
                post = run_hook(
                    {
                        "session_id": "sess-user-prot",
                        "cwd": str(root),
                        "hook_event_name": "PostToolUse",
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(path)},
                    },
                    event="post-tool-use",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertEqual(post, {})

            stop = run_hook(
                {
                    "session_id": "sess-user-prot",
                    "cwd": str(root),
                    "hook_event_name": "Stop",
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop, {})

            # Если агент добавит нарушение в свою новую строку, хук поймает только ее.
            run_hook(
                {
                    "session_id": "sess-user-prot-2",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(untracked)},
                },
                event="pre-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            untracked.write_text(
                untracked.read_text(encoding="utf-8") + "# Агентское — тире\n",
                encoding="utf-8",
            )
            post_bad = run_hook(
                {
                    "session_id": "sess-user-prot-2",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(untracked)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            ctx = post_bad["hookSpecificOutput"]["additionalContext"]
            self.assertIn("user_new.py:4", ctx)
            self.assertNotIn("user_new.py:1", ctx)
            self.assertNotIn("normalize_chars.py", ctx)

    def test_no_changes_and_repeated_stop_without_host_flag(self) -> None:
        """При отсутствии правок Stop молчит, а повторный Stop без флага хоста не зацикливается."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            artifact = root / "artifacts"

            run_hook(
                {"session_id": "sess-empty", "cwd": str(root), "hook_event_name": "SessionStart"},
                event="session-start",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(
                run_hook(
                    {"session_id": "sess-empty", "cwd": str(root), "stop_hook_active": False},
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                ),
                {},
            )
            self.assertEqual(
                run_hook(
                    {
                        "conversationId": "conv-empty",
                        "cwd": str(root),
                        "artifactDirectoryPath": str(artifact),
                        "terminationReason": "NO_TOOL_CALL",
                        "continuationActive": False,
                    },
                    host="agy",
                    event="stop",
                ),
                {"decision": ""},
            )

            # Повторный Stop с stop_hook_active=False не блокирует второй раз.
            target = root / "bad.py"
            target.write_text(BAD_PY, encoding="utf-8")
            run_hook(
                {
                    "session_id": "sess-repeat",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            first = run_hook(
                {"session_id": "sess-repeat", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(first["decision"], "block")
            second = run_hook(
                {"session_id": "sess-repeat", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(second, {})


if __name__ == "__main__":
    unittest.main()
