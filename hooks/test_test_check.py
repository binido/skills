#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK_SCRIPT = Path(__file__).resolve().with_name("test_check.py")


def run_hook(
    payload: dict,
    *,
    host: str | None = None,
    event: str | None = None,
    env_extra: dict[str, str] | None = None,
) -> dict:
    """Запускает test_check.py с переданным JSON на stdin и разбирает stdout."""
    cmd = [sys.executable, str(HOOK_SCRIPT)]
    if host:
        cmd.extend(["--host", host])
    if event:
        cmd.extend(["--event", event])
    env = os.environ.copy()
    env.pop("TEST_HOOK_DISABLE", None)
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


def init_git_repo(root: Path) -> None:
    """Инициализирует локальный git-репозиторий для проверок diff и status."""
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)


class TestHookTests(unittest.TestCase):
    """Тесты хука проверки временных и постоянных тестов для AGY, Codex и Claude Code."""

    def test_temp_tests_allowed_during_work_and_blocked_on_stop(self) -> None:
        """Временные тесты не мешают в PostToolUse, но блокируют Stop пока не удалены."""
        cases = (
            ("py-tmp-dir", "tests/tmp/test_compat.py", "def test_old():\n    assert 1 == 1\n"),
            ("ts-tmp-dir", "src/__tests__/tmp/check.test.ts", "test('x', () => expect(1).toBe(1))\n"),
            ("go-tmp-name", "pkg/parser_tmp_test.go", "package pkg\nfunc TestTmp() {}\n"),
        )
        for case_id, rel_path, content in cases:
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                plugin_data = root / "plugin-data"
                target = root / rel_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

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
                self.assertEqual(post, {})

                stop_blocked = run_hook(
                    {
                        "session_id": f"sess-{case_id}",
                        "cwd": str(root),
                        "stop_hook_active": False,
                    },
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertEqual(stop_blocked["decision"], "block")
                self.assertIn(rel_path, stop_blocked["reason"])

                # После удаления временного файла и пустой папки tmp Stop пропускает.
                target.unlink()
                if target.parent.name in ("tmp", "_tmp"):
                    target.parent.rmdir()
                stop_clean = run_hook(
                    {
                        "session_id": f"sess-{case_id}",
                        "cwd": str(root),
                        "stop_hook_active": False,
                    },
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertEqual(stop_clean, {})

    def test_stop_catches_shell_created_tmp_test_and_empty_tmp_dir(self) -> None:
        """Stop находит временный тест из git status и пустую папку tmp после удаления файла."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact = root / "artifacts"
            init_git_repo(root)

            shell_tmp = root / "tests" / "tmp" / "test_from_shell.py"
            shell_tmp.parent.mkdir(parents=True)
            shell_tmp.write_text("def test_probe():\n    assert 2 + 2 == 4\n", encoding="utf-8")

            stop_shell = run_hook(
                {
                    "conversationId": "conv-shell",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "terminationReason": "NO_TOOL_CALL",
                    "continuationActive": False,
                },
                host="agy",
                event="stop",
            )
            self.assertEqual(stop_shell["decision"], "continue")
            self.assertIn("tests/tmp/test_from_shell.py", stop_shell["reason"])

            # Регистрируем файл через PostToolUse, затем удаляем только файл, оставив пустую tmp.
            run_hook(
                {
                    "conversationId": "conv-dir",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "toolCall": {"name": "write_file", "args": {"Path": str(shell_tmp)}},
                },
                host="agy",
                event="post-tool-use",
            )
            shell_tmp.unlink()

            stop_empty_dir = run_hook(
                {
                    "conversationId": "conv-dir",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "terminationReason": "NO_TOOL_CALL",
                    "continuationActive": False,
                },
                host="agy",
                event="stop",
            )
            self.assertEqual(stop_empty_dir["decision"], "continue")
            self.assertIn("tests/tmp/", stop_empty_dir["reason"])

    def test_permanent_test_hard_issues_delivered_in_agy_and_block_stop_once(self) -> None:
        """Жесткие дефекты в постоянных тестах приходят в PreInvocation и блокируют Stop один раз."""
        cases = (
            ("js-only", "auth.test.ts", "it.only('logs in', () => {\n  expect(res).toBe(200)\n})\n", ".only"),
            ("py-skip", "test_api.py", "@pytest.mark.skip\ndef test_a():\n    assert res == 1\n", "skip"),
            ("py-tautology", "test_ok.py", "def test_ok():\n    assert True\n", "tautological"),
            ("py-empty", "test_no_assert.py", "def test_runs():\n    run_job()\n", "no assertions"),
        )
        for case_id, filename, content, expected_hint in cases:
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                artifact = root / "artifacts"
                target = root / filename
                target.write_text(content, encoding="utf-8")

                post = run_hook(
                    {
                        "conversationId": f"conv-{case_id}",
                        "cwd": str(root),
                        "artifactDirectoryPath": str(artifact),
                        "toolCall": {"name": "write_file", "args": {"Path": str(target)}},
                    },
                    host="agy",
                    event="post-tool-use",
                )
                self.assertEqual(post, {})

                pre = run_hook(
                    {
                        "conversationId": f"conv-{case_id}",
                        "cwd": str(root),
                        "artifactDirectoryPath": str(artifact),
                        "invocationNum": 1,
                    },
                    host="agy",
                    event="pre-invocation",
                )
                msg = pre["injectSteps"][0]["systemMessage"]["systemMessage"]
                self.assertIn(expected_hint, msg)

                stop1 = run_hook(
                    {
                        "conversationId": f"conv-{case_id}",
                        "cwd": str(root),
                        "artifactDirectoryPath": str(artifact),
                        "terminationReason": "NO_TOOL_CALL",
                        "continuationActive": False,
                    },
                    host="agy",
                    event="stop",
                )
                self.assertEqual(stop1["decision"], "continue")
                self.assertIn(expected_hint, stop1["reason"])

                stop2 = run_hook(
                    {
                        "conversationId": f"conv-{case_id}",
                        "cwd": str(root),
                        "artifactDirectoryPath": str(artifact),
                        "terminationReason": "NO_TOOL_CALL",
                        "continuationActive": True,
                    },
                    host="agy",
                    event="stop",
                )
                self.assertEqual(stop2, {"decision": ""})

    def test_bloat_nudges_once_in_post_tool_use_without_blocking_stop(self) -> None:
        """Раздувание постоянного теста дает мягкую подсказку один раз и не блокирует Stop."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            target = root / "test_many.py"
            body = "\n".join(
                f"def test_case_{i}():\n    assert compute({i}) == {i}\n"
                for i in range(9)
            )
            target.write_text(body, encoding="utf-8")

            first = run_hook(
                {
                    "session_id": "sess-bloat",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            ctx = first["hookSpecificOutput"]["additionalContext"]
            self.assertIn("added 9 test cases", ctx)

            # Повторная мелкая правка того же файла не спамит тем же предупреждением.
            target.write_text(body + "\ndef test_case_9():\n    assert compute(9) == 9\n", encoding="utf-8")
            second = run_hook(
                {
                    "session_id": "sess-bloat",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(second, {})

            stop = run_hook(
                {
                    "session_id": "sess-bloat",
                    "cwd": str(root),
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop, {})

    def test_git_diff_ignores_legacy_skip_and_allows_conditional_skipif(self) -> None:
        """В tracked git-файле старые skip вне diff и новый skipif не вызывают срабатывания."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            init_git_repo(root)

            legacy = root / "test_legacy.py"
            legacy_body = "@pytest.mark.skip\ndef test_old():\n    assert old() == 1\n"
            legacy.write_text(legacy_body, encoding="utf-8")
            subprocess.run(["git", "add", "test_legacy.py"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "legacy"], cwd=root, check=True)

            legacy.write_text(
                legacy_body
                + "\n@pytest.mark.skipif(sys.platform == 'win32', reason='posix')\n"
                + "def test_new():\n    assert new_fn() == 2\n",
                encoding="utf-8",
            )
            res = run_hook(
                {
                    "session_id": "sess-git",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(legacy)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(res, {})

    def test_disable_env_non_test_file_and_invalid_json_fail_open(self) -> None:
        """TEST_HOOK_DISABLE=1, обычный файл кода и битый stdin не мешают агенту."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            app_file = root / "service.py"
            app_file.write_text("assert True\n", encoding="utf-8")
            bad_test = root / "test_bad.py"
            bad_test.write_text("def test_x():\n    assert True\n", encoding="utf-8")

            non_test = run_hook(
                {
                    "session_id": "sess-app",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(app_file)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(non_test, {})

            disabled = run_hook(
                {
                    "session_id": "sess-off",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(bad_test)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data), "TEST_HOOK_DISABLE": "1"},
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


if __name__ == "__main__":
    unittest.main()
