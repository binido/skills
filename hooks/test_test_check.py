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
        """Stop находит временный тест, созданный агентом через shell, и пустую папку tmp."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifact = root / "artifacts"
            init_git_repo(root)

            run_hook(
                {
                    "conversationId": "conv-shell",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "hookEventName": "SessionStart",
                },
                host="agy",
                event="session-start",
            )
            run_hook(
                {
                    "conversationId": "conv-shell",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "touch tests/tmp/test_from_shell.py"}},
                },
                host="agy",
                event="pre-tool-use",
            )

            shell_tmp = root / "tests" / "tmp" / "test_from_shell.py"
            shell_tmp.parent.mkdir(parents=True)
            shell_tmp.write_text("def test_probe():\n    assert 2 + 2 == 4\n", encoding="utf-8")

            run_hook(
                {
                    "conversationId": "conv-shell",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "touch tests/tmp/test_from_shell.py"}},
                },
                host="agy",
                event="post-tool-use",
            )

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
            ("py-empty", "test_no_assert.py", "def test_runs():\n    pass\n", "no assertions"),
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

    def test_justified_skips_pass_without_blocking(self) -> None:
        """Обоснованные и условные пропуски в Python, Rust, Go, JS и Java не блокируют Stop."""
        valid_cases = (
            (
                "py-reason-service",
                "test_redis.py",
                '@pytest.mark.skip(reason="requires live Redis")\ndef test_cache():\n    assert get_key() == 1\n',
            ),
            (
                "py-unittest-hardware",
                "test_gpu.py",
                '@unittest.skip("requires GPU hardware")\ndef test_cuda():\n    assert compute() == 1\n',
            ),
            (
                "rust-ignore-reason",
                "db_test.rs",
                '#[test]\n#[ignore = "requires Docker daemon"]\nfn reads_db() {\n    assert_eq!(1, 1);\n}\n',
            ),
            (
                "rust-ignore-comment",
                "pg_test.rs",
                '// Integration test requires local postgres\n#[test]\n#[ignore]\nfn reads_pg() {\n    assert_eq!(1, 1);\n}\n',
            ),
            (
                "go-conditional-skip",
                "api_test.go",
                'package api\nfunc TestLive(t *testing.T) {\n\tif testing.Short() {\n\t\tt.Skip("integration")\n\t}\n\tif got := call(); got != 1 {\n\t\tt.Fatalf("bad")\n\t}\n}\n',
            ),
            (
                "java-disabled-reason",
                "StorageTest.java",
                'class StorageTest {\n  @Test\n  @Disabled("requires external S3")\n  void uploads() { Assertions.assertEquals(1, 1); }\n}\n',
            ),
            (
                "js-conditional-skip",
                "cli.test.ts",
                "test('posix', () => {\n  test.skip(process.platform === 'win32', 'posix only')\n  expect(run()).toBe(0)\n})\n",
            ),
            (
                "js-commented-skip",
                "stripe.test.ts",
                "// requires live external service\nit.skip('charges card', () => {\n  expect(charge()).toBe(200)\n})\n",
            ),
        )
        for case_id, filename, content in valid_cases:
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                plugin_data = root / "plugin-data"
                target = root / filename
                target.write_text(content, encoding="utf-8")

                post = run_hook(
                    {
                        "session_id": f"sess-valid-{case_id}",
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
                        "session_id": f"sess-valid-{case_id}",
                        "cwd": str(root),
                        "stop_hook_active": False,
                    },
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertEqual(stop, {})

        # Пользовательская причина без явного env/platform маркера дает мягкое предупреждение без блокировки.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            target = root / "test_custom_skip.py"
            target.write_text(
                '@pytest.mark.skip(reason="waiting for product decision on billing")\n'
                'def test_billing():\n    assert bill() == 10\n',
                encoding="utf-8",
            )
            post = run_hook(
                {
                    "session_id": "sess-custom-skip",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertIn("Advisory", post["hookSpecificOutput"]["additionalContext"])
            stop = run_hook(
                {
                    "session_id": "sess-custom-skip",
                    "cwd": str(root),
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop, {})

    def test_unjustified_skips_still_block_stop(self) -> None:
        """Пустые, формальные и ничем не обоснованные пропуски по-прежнему блокируют Stop."""
        bad_cases = (
            ("py-empty-reason", "test_a.py", '@pytest.mark.skip(reason="")\ndef test_a():\n    assert f() == 1\n'),
            ("py-todo-reason", "test_b.py", '@pytest.mark.skip(reason="todo")\ndef test_b():\n    assert f() == 1\n'),
            ("rust-bare-ignore", "calc_test.rs", '#[test]\n#[ignore]\nfn adds() {\n    assert_eq!(1, 1);\n}\n'),
            ("js-bare-skip", "app.test.ts", "it.skip('works', () => {\n  expect(1).toBe(1)\n})\n"),
            ("go-bare-skip", "svc_test.go", 'package svc\nfunc TestSvc(t *testing.T) {\n\tt.Skip()\n\tt.Errorf("x")\n}\n'),
            ("java-bare-disabled", "AppTest.java", 'class AppTest {\n  @Test\n  @Disabled\n  void runs() { Assertions.assertTrue(ok()); }\n}\n'),
        )
        for case_id, filename, content in bad_cases:
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                plugin_data = root / "plugin-data"
                target = root / filename
                target.write_text(content, encoding="utf-8")

                post = run_hook(
                    {
                        "session_id": f"sess-bad-{case_id}",
                        "cwd": str(root),
                        "tool_name": "Write",
                        "tool_input": {"file_path": str(target)},
                    },
                    event="post-tool-use",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertIn("unjustified skip", post["hookSpecificOutput"]["additionalContext"])

                stop = run_hook(
                    {
                        "session_id": f"sess-bad-{case_id}",
                        "cwd": str(root),
                        "stop_hook_active": False,
                    },
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertEqual(stop["decision"], "block")

    def test_indirect_helper_assertions_and_opaque_calls_do_not_block_stop(self) -> None:
        """Тесты с проверками через хелперы проходят чисто, а непрозрачный вызов только предупреждает."""
        clean_cases = (
            (
                "py-helper-name",
                "test_orders.py",
                "def test_create_order(client):\n    validate_order_response(client.post('/orders'))\n",
            ),
            (
                "py-helper-import",
                "test_flow.py",
                "from tests.helpers import run_golden_scenario\n\ndef test_flow():\n    run_golden_scenario('basic')\n",
            ),
            (
                "go-helper-t",
                "parser_test.go",
                'package parser\nfunc TestParse(t *testing.T) {\n\trunParseCase(t, "basic")\n}\n',
            ),
        )
        for case_id, filename, content in clean_cases:
            with self.subTest(case=case_id), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                plugin_data = root / "plugin-data"
                target = root / filename
                target.write_text(content, encoding="utf-8")

                post = run_hook(
                    {
                        "session_id": f"sess-helper-{case_id}",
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
                        "session_id": f"sess-helper-{case_id}",
                        "cwd": str(root),
                        "stop_hook_active": False,
                    },
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                )
                self.assertEqual(stop, {})

        # Непрозрачный вызов без явного хелпера дает предупреждение, но не блокирует Stop.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            target = root / "test_opaque.py"
            target.write_text("def test_runs():\n    run_job()\n", encoding="utf-8")

            post = run_hook(
                {
                    "session_id": "sess-opaque",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(target)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertIn("no direct assertions", post["hookSpecificOutput"]["additionalContext"])

            stop = run_hook(
                {
                    "session_id": "sess-opaque",
                    "cwd": str(root),
                    "stop_hook_active": False,
                },
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop, {})

    def test_preexisting_user_tmp_files_and_uncommitted_edits_are_protected(self) -> None:
        """Существовавшие до агента временные файлы и незакоммиченные правки пользователя не блокируются."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            init_git_repo(root)

            # Пользовательский временный файл существовал до начала сессии.
            user_tmp = root / "tests" / "tmp" / "test_user_old.py"
            user_tmp.parent.mkdir(parents=True)
            user_tmp.write_text("def test_u():\n    assert 1 == 1\n", encoding="utf-8")

            # Пользовательский постоянный тест с незакоммиченным skip.
            user_perm = root / "tests" / "test_auth.py"
            user_perm.write_text("def test_init():\n    assert ok()\n", encoding="utf-8")
            subprocess.run(["git", "add", "tests/test_auth.py"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)
            user_perm.write_text(
                "@pytest.mark.skip\ndef test_user_wip():\n    assert ok()\n",
                encoding="utf-8",
            )

            run_hook(
                {"session_id": "sess-prot", "cwd": str(root), "hook_event_name": "SessionStart"},
                event="session-start",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )

            # Агент запускает shell без создания файлов и добавляет чистый тест в user_perm.
            run_hook(
                {
                    "session_id": "sess-prot",
                    "cwd": str(root),
                    "tool_name": "Bash",
                    "tool_input": {"command": "pytest"},
                },
                event="pre-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            run_hook(
                {
                    "session_id": "sess-prot",
                    "cwd": str(root),
                    "tool_name": "Bash",
                    "tool_input": {"command": "pytest"},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )

            run_hook(
                {
                    "session_id": "sess-prot",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(user_perm)},
                },
                event="pre-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            user_perm.write_text(
                user_perm.read_text(encoding="utf-8") + "\ndef test_agent_ok():\n    assert check_role()\n",
                encoding="utf-8",
            )
            post_edit = run_hook(
                {
                    "session_id": "sess-prot",
                    "cwd": str(root),
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(user_perm)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(post_edit, {})

            stop_clean = run_hook(
                {"session_id": "sess-prot", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop_clean, {})

            # Теперь агент создает свой временный файл через shell рядом с файлом пользователя.
            run_hook(
                {"session_id": "sess-prot", "cwd": str(root), "hook_event_name": "UserPromptSubmit"},
                event="user-prompt-submit",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            run_hook(
                {
                    "session_id": "sess-prot",
                    "cwd": str(root),
                    "tool_name": "Bash",
                    "tool_input": {"command": "cat > tests/tmp/test_agent_new.py"},
                },
                event="pre-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            agent_tmp = root / "tests" / "tmp" / "test_agent_new.py"
            agent_tmp.write_text("def test_probe():\n    assert 2 == 2\n", encoding="utf-8")
            run_hook(
                {
                    "session_id": "sess-prot",
                    "cwd": str(root),
                    "tool_name": "Bash",
                    "tool_input": {"command": "cat > tests/tmp/test_agent_new.py"},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )

            stop_mixed = run_hook(
                {"session_id": "sess-prot", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop_mixed["decision"], "block")
            self.assertIn("tests/tmp/test_agent_new.py", stop_mixed["reason"])
            self.assertNotIn("test_user_old.py", stop_mixed["reason"])

            # В AGY PreInvocation(invocationNum=0) обновляет базу между ходами, защищая файл пользователя,
            # а Codex exec_command отслеживает новый временный файл агента.
            artifact = root / "artifacts"
            between_turns = root / "tests" / "tmp" / "test_between_turns.py"
            between_turns.write_text("def test_b():\n    assert 1 == 1\n", encoding="utf-8")
            run_hook(
                {
                    "conversationId": "conv-turn-refresh",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "hookEventName": "PreInvocation",
                    "invocationNum": 0,
                },
                host="agy",
                event="pre-invocation",
            )
            self.assertEqual(
                run_hook(
                    {
                        "conversationId": "conv-turn-refresh",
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

            run_hook(
                {"session_id": "sess-codex-exec", "cwd": str(root), "hook_event_name": "SessionStart"},
                event="session-start",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            run_hook(
                {"session_id": "sess-codex-exec", "cwd": str(root), "tool_name": "exec_command", "tool_input": {"cmd": "touch"}},
                event="pre-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            codex_tmp = root / "tests" / "tmp" / "test_codex_shell.py"
            codex_tmp.write_text("def test_c():\n    assert 1 == 1\n", encoding="utf-8")
            run_hook(
                {"session_id": "sess-codex-exec", "cwd": str(root), "tool_name": "exec_command", "tool_input": {"cmd": "touch"}},
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            codex_stop = run_hook(
                {"session_id": "sess-codex-exec", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(codex_stop["decision"], "block")
            self.assertIn("tests/tmp/test_codex_shell.py", codex_stop["reason"])
            self.assertNotIn("test_between_turns.py", codex_stop["reason"])

    def test_unknown_origin_tmp_files_never_block_stop(self) -> None:
        """При отсутствии базы и действий агента неизвестный tmp-файл не блокирует Stop."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            artifact = root / "artifacts"
            init_git_repo(root)

            orphan = root / "tests" / "tmp" / "test_orphan.py"
            orphan.parent.mkdir(parents=True)
            orphan.write_text("def test_o():\n    assert 1 == 1\n", encoding="utf-8")

            # В Codex/Claude возвращается неблокирующее предупреждение без decision=block.
            codex_stop = run_hook(
                {"session_id": "sess-unknown", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertNotIn("decision", codex_stop)
            self.assertIn("unknown origin", codex_stop["systemMessage"])
            self.assertIn("do not delete", codex_stop["systemMessage"])

            # В AGY Stop не блокирует остановку.
            agy_stop = run_hook(
                {
                    "conversationId": "conv-unknown",
                    "cwd": str(root),
                    "artifactDirectoryPath": str(artifact),
                    "terminationReason": "NO_TOOL_CALL",
                    "continuationActive": False,
                },
                host="agy",
                event="stop",
            )
            self.assertEqual(agy_stop, {"decision": ""})

    def test_no_changes_repeated_stop_and_hook_configs_valid(self) -> None:
        """Нет ложных срабатываний без правок, повторный Stop не зацикливается, конфиги валидны."""
        repo_root = Path(__file__).resolve().parent.parent
        agy_cfg = json.loads((repo_root / "hooks.json").read_text(encoding="utf-8"))
        cc_cfg = json.loads((repo_root / "hooks" / "claude-codex-hooks.json").read_text(encoding="utf-8"))
        self.assertIn("SessionStart", agy_cfg["test-check"])
        self.assertIn("PreToolUse", agy_cfg["test-check"])
        self.assertIn("SessionStart", cc_cfg["hooks"])
        self.assertIn("UserPromptSubmit", cc_cfg["hooks"])
        self.assertIn("PreToolUse", cc_cfg["hooks"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_data = root / "plugin-data"
            init_git_repo(root)

            run_hook(
                {"session_id": "sess-zero", "cwd": str(root), "hook_event_name": "SessionStart"},
                event="session-start",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(
                run_hook(
                    {"session_id": "sess-zero", "cwd": str(root), "stop_hook_active": False},
                    event="stop",
                    env_extra={"PLUGIN_DATA": str(plugin_data)},
                ),
                {},
            )

            # Повторный Stop с stop_hook_active=False не блокирует второй раз.
            tmp_test = root / "tests" / "tmp" / "test_once.py"
            tmp_test.parent.mkdir(parents=True)
            tmp_test.write_text("def test_x():\n    assert 1 == 1\n", encoding="utf-8")
            run_hook(
                {
                    "session_id": "sess-rep",
                    "cwd": str(root),
                    "tool_name": "Write",
                    "tool_input": {"file_path": str(tmp_test)},
                },
                event="post-tool-use",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            stop1 = run_hook(
                {"session_id": "sess-rep", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop1["decision"], "block")
            stop2 = run_hook(
                {"session_id": "sess-rep", "cwd": str(root), "stop_hook_active": False},
                event="stop",
                env_extra={"PLUGIN_DATA": str(plugin_data)},
            )
            self.assertEqual(stop2, {})


if __name__ == "__main__":
    unittest.main()
