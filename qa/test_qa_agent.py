"""Unit tests for the detect, approve, and run workflow."""

import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import call, patch

import qa_agent
from qa import run_regression


BASE = "a" * 40
NEXT = "b" * 40
DIRECT = "DNG-TC-010"
INDIRECT = "DNG-TC-002"
BEFORE = "# 던전 입장\n\n- DNG-R001: 최대 3회\n- DNG-R002: 최소 레벨 30\n"
AFTER = BEFORE.replace("최대 3회", "최대 5회")


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.commit = BASE
        self.previous = BEFORE
        self.refs = {"qa-v1.0": BASE, "release/v1.0": BASE, BASE: BASE}
        self.requirements_at_commit = {BASE: BEFORE}
        self.write(qa_agent.REQUIREMENTS, AFTER)
        self.write("specs/game/dungeon-entry-test-plan.md", "# v1.1 테스트 계획")
        self.write(
            run_regression.SPEC,
            f"test('{DIRECT} 입장 횟수', () => {{}});\n"
            f"test('{INDIRECT} 레벨 한계', () => {{}});\n",
        )
        self.write_json(qa_agent.TRACEABILITY, {"DNG-R001": [DIRECT], "DNG-R002": [INDIRECT]})
        self.ai = {
            "changed_rules": [{
                "rule_id": "DNG-R001",
                "change_type": "MODIFIED",
                "before": "최대 3회",
                "after": "최대 5회",
            }],
            "direct_tests": [{"tc_id": DIRECT}],
            "indirect_tests": [{"tc_ids": [INDIRECT]}],
        }
        self.write_json(qa_agent.AI_REPORT, self.ai)
        self.write_json(qa_agent.EVALUATION_REPORT, {"verdict": "APPROVED"})
        self.write(run_regression.PLAYWRIGHT_CLI, "// Playwright CLI fixture")
        self.mock_git = self.start_patch(qa_agent, "git_output", side_effect=self.fake_git)
        self.start_patch(run_regression.shutil, "which", return_value="mock-node")
        self.playwright = self.start_patch(run_regression.subprocess, "run")

    def start_patch(self, target, name, **options):
        patcher = patch.object(target, name, **options)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def fake_git(self, root, *args):
        self.assertEqual(root, self.root)
        if args == ("rev-parse", "--verify", "HEAD"):
            return f"{self.commit}\n".encode("ascii")
        if args[:3] == ("rev-parse", "--verify", "--end-of-options"):
            revision, = args[3:]
            self.assertTrue(revision.endswith("^{commit}"))
            commit = self.refs.get(revision[:-len("^{commit}")])
            if commit is None:
                raise qa_agent.RunError("fatal: Needed a single revision")
            return f"{commit}\n".encode("ascii")
        self.assertEqual(args[0], "show")
        commit, _, path = args[1].partition(":")
        self.assertEqual(path, qa_agent.REQUIREMENTS)
        content = self.previous if commit == self.commit else self.requirements_at_commit[commit]
        return content.encode("utf-8")

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode("utf-8"))

    def write_json(self, name, value):
        self.write(name, json.dumps(value, ensure_ascii=False))

    def read_json(self, name):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def invoke(self, *arguments):
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = qa_agent.main(arguments, root=self.root)
        return code, output.getvalue(), errors.getvalue()

    def detect_and_approve(self):
        for arguments in (("detect",), ("approve", "--confirm")):
            code, _, errors = self.invoke(*arguments)
            self.assertEqual((code, errors), (0, ""))

    def invoke_run(self, scope="direct", run_id="unit"):
        return self.invoke("run", "--scope", scope, "--run-id", run_id)

    def assert_run_blocked(self, text):
        code, _, errors = self.invoke_run()
        self.assertEqual(code, 2)
        self.assertIn(text, errors)
        self.assertIn("재검수", errors)
        self.playwright.assert_not_called()
        self.assertFalse((self.root / "artifacts/runs").exists())

    def mock_results(self, ids, code=0):
        def run(command, *, cwd, env, check):
            self.assertEqual(cwd, self.root)
            self.assertIn("--project=chromium", command)
            specs = [
                {
                    "title": f"{tc_id} 테스트",
                    "tests": [{
                        "projectName": "chromium",
                        "status": "unexpected" if code else "expected",
                        "results": [{"status": "failed" if code else "passed"}],
                    }],
                }
                for tc_id in ids
            ]
            report = {"suites": [{"specs": specs}], "errors": [], "stats": {"duration": 12}}
            Path(env["PLAYWRIGHT_JSON_OUTPUT_FILE"]).write_text(json.dumps(report), encoding="utf-8")
            return subprocess.CompletedProcess(command, code)

        self.playwright.side_effect = run

    def test_normal_approval_and_regression_run(self):
        ai_before = (self.root / qa_agent.AI_REPORT).read_bytes()
        evaluator_before = (self.root / qa_agent.EVALUATION_REPORT).read_bytes()
        self.detect_and_approve()
        context = self.read_json(qa_agent.CHANGE_CONTEXT)
        manifest = self.read_json(qa_agent.APPROVAL_MANIFEST)
        self.assertEqual(context["changed_rule_ids"], ["DNG-R001"])
        self.assertEqual(context["selected_tc_ids"], [DIRECT])
        self.assertEqual(context["base_commit"], BASE)
        self.assertEqual(context["head_commit"], BASE)
        self.assertEqual(context["base_ref"], "HEAD")
        self.assertEqual(manifest["base_commit"], BASE)
        self.assertEqual(manifest["head_commit"], BASE)
        self.assertTrue(manifest["approved"])
        self.assertIsNotNone(datetime.fromisoformat(manifest["approved_at"]).utcoffset())
        self.assertEqual(set(manifest["sha256"]), set(qa_agent.APPROVAL_FILES))
        for name, digest in manifest["sha256"].items():
            self.assertEqual(digest, hashlib.sha256((self.root / name).read_bytes()).hexdigest())
        for name in (qa_agent.REQUIREMENTS, qa_agent.TRACEABILITY):
            self.assertEqual(context["sha256"][name], manifest["sha256"][name])
        self.assertEqual((self.root / qa_agent.AI_REPORT).read_bytes(), ai_before)
        self.assertEqual((self.root / qa_agent.EVALUATION_REPORT).read_bytes(), evaluator_before)
        self.mock_results([DIRECT, INDIRECT])
        code, output, errors = self.invoke_run(scope="regression")
        self.assertEqual((code, errors), (0, ""))
        self.assertIn(f"Result Analyzer 입력 {self.root / 'artifacts/runs/unit/playwright.json'}", output)
        self.assertEqual(self.read_json("artifacts/runs/unit/run-summary.json")["selected_tc_ids"], [INDIRECT, DIRECT])

    def test_direct_run_preserves_test_failure_exit_code_and_report_path(self):
        self.detect_and_approve()
        self.mock_results([DIRECT], code=1)
        code, output, _ = self.invoke_run()
        self.assertEqual(code, 1)
        self.assertIn("Result Analyzer 입력", output)

    def test_run_preserves_runner_error_code(self):
        self.detect_and_approve()
        self.playwright.return_value = subprocess.CompletedProcess([], 1)
        code, output, errors = self.invoke_run()
        self.assertEqual(code, 2)
        self.assertIn("playwright.json", errors)
        self.assertNotIn("Result Analyzer 입력", output)

    def test_evaluator_rejection_prevents_manifest(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        self.write_json(qa_agent.EVALUATION_REPORT, {"verdict": "REJECTED"})
        code, _, errors = self.invoke("approve", "--confirm")
        self.assertEqual(code, 2)
        self.assertIn("REJECTED", errors)
        self.assertFalse((self.root / qa_agent.APPROVAL_MANIFEST).exists())

    def test_human_confirmation_is_required(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        code, _, errors = self.invoke("approve")
        self.assertEqual(code, 2)
        self.assertIn("--confirm", errors)
        self.assert_run_blocked("approval-manifest.json")

    def test_unapproved_run_is_blocked_even_with_approved_evaluation(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        self.assert_run_blocked("approval-manifest.json")

    def test_invalid_manifest_is_blocked(self):
        self.detect_and_approve()
        manifest = self.read_json(qa_agent.APPROVAL_MANIFEST)
        manifest["approved"] = False
        self.write_json(qa_agent.APPROVAL_MANIFEST, manifest)
        self.assert_run_blocked("사람 승인 기록이 유효하지 않습니다")

    def test_requirement_change_after_approval_is_blocked(self):
        self.detect_and_approve()
        self.write(qa_agent.REQUIREMENTS, AFTER.replace("최대 5회", "최대 6회"))
        self.assert_run_blocked(qa_agent.REQUIREMENTS)

    def test_test_code_change_after_approval_is_blocked(self):
        self.detect_and_approve()
        self.write(run_regression.SPEC, "// 승인 이후 추가된 코드")
        self.assert_run_blocked(run_regression.SPEC)

    def test_report_changes_after_approval_are_blocked(self):
        self.detect_and_approve()
        for name in (qa_agent.IMPACT_REPORT, qa_agent.AI_REPORT, qa_agent.EVALUATION_REPORT):
            with self.subTest(report=name):
                path = self.root / name
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                self.assert_run_blocked(name)
                path.write_bytes(original)

    def test_head_change_after_approval_is_blocked(self):
        self.detect_and_approve()
        self.commit = NEXT
        self.assert_run_blocked("현재 HEAD가 다릅니다")

    def test_head_change_after_detection_requires_new_detection(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        self.commit = NEXT
        code, _, errors = self.invoke("approve", "--confirm")
        self.assertEqual(code, 2)
        self.assertIn("변경 감지에 기록된 HEAD와 현재 HEAD가 다릅니다", errors)
        self.assertFalse((self.root / qa_agent.APPROVAL_MANIFEST).exists())

    def test_tag_commit_or_branch_detects_committed_changes(self):
        self.commit = NEXT
        self.previous = AFTER
        self.assertEqual(self.invoke("detect")[0], 0)
        self.assertEqual(self.read_json(qa_agent.IMPACT_REPORT)["changes"], [])
        for ref in ("qa-v1.0", BASE, "release/v1.0"):
            with self.subTest(ref=ref):
                code, output, errors = self.invoke("detect", "--base", ref)
                self.assertEqual((code, errors), (0, ""))
                self.assertIn(BASE, output)
                self.assertIn(NEXT, output)
                context = self.read_json(qa_agent.CHANGE_CONTEXT)
                self.assertEqual(context["base_ref"], ref)
                self.assertEqual(context["base_commit"], BASE)
                self.assertEqual(context["head_commit"], NEXT)
                self.assertEqual(self.read_json(qa_agent.IMPACT_REPORT)["changes"], self.ai["changed_rules"])

    def test_historical_base_remains_pinned_after_branch_moves(self):
        self.commit = NEXT
        self.previous = AFTER
        ref = "release/v1.0"
        self.assertEqual(self.invoke("detect", "--base", ref)[0], 0)
        self.refs[ref] = NEXT
        self.assertEqual(self.invoke("approve", "--confirm")[0], 0)
        manifest = self.read_json(qa_agent.APPROVAL_MANIFEST)
        self.assertEqual(manifest["base_ref"], ref)
        self.assertEqual(manifest["base_commit"], BASE)
        self.assertEqual(manifest["head_commit"], NEXT)
        self.mock_results([DIRECT])
        self.assertEqual(self.invoke_run()[0], 0)
        resolve_call = call(
            self.root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"
        )
        self.assertEqual(self.mock_git.call_args_list.count(resolve_call), 1)

    def test_run_compares_head_to_approved_head_even_if_it_returns_to_base(self):
        self.commit = NEXT
        self.previous = AFTER
        self.assertEqual(self.invoke("detect", "--base", "qa-v1.0")[0], 0)
        self.assertEqual(self.invoke("approve", "--confirm")[0], 0)
        self.commit = BASE
        self.assert_run_blocked("현재 HEAD가 다릅니다")

    def test_invalid_or_non_commit_ref_returns_two_without_replacing_records(self):
        self.detect_and_approve()
        paths = [self.root / name for name in (qa_agent.IMPACT_REPORT, qa_agent.CHANGE_CONTEXT, qa_agent.APPROVAL_MANIFEST)]
        before = [path.read_bytes() for path in paths]
        for ref in ("missing-ref", "blob-tag", "--help"):
            with self.subTest(ref=ref):
                code, _, errors = self.invoke("detect", f"--base={ref}")
                self.assertEqual(code, 2)
                self.assertIn(f"기준 Git 참조 {ref!r}", errors)
                self.assertEqual([path.read_bytes() for path in paths], before)

    def test_head_only_legacy_detection_record_can_still_be_approved(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        context = self.read_json(qa_agent.CHANGE_CONTEXT)
        del context["head_commit"], context["base_ref"]
        self.write_json(qa_agent.CHANGE_CONTEXT, context)
        self.assertEqual(self.invoke("approve", "--confirm")[0], 0)
        self.assertEqual(self.read_json(qa_agent.APPROVAL_MANIFEST)["head_commit"], BASE)

    def test_new_detection_invalidates_previous_approval(self):
        with patch.object(qa_agent, "utc_now", side_effect=[
            "2026-12-24T01:00:00+00:00",
            "2026-12-24T01:00:01+00:00",
            "2026-12-24T01:00:02+00:00",
        ]):
            self.detect_and_approve()
            self.assertEqual(self.invoke("detect")[0], 0)
        self.assert_run_blocked(qa_agent.CHANGE_CONTEXT)

    def test_reusing_run_id_preserves_existing_results(self):
        self.detect_and_approve()
        report = "artifacts/runs/unit/playwright.json"
        self.write_json(report, {"previous": True})
        before = (self.root / report).read_bytes()
        code, output, errors = self.invoke_run()
        self.assertEqual(code, 2)
        self.assertIn("이미 존재하는 run-id", errors)
        self.assertNotIn("Result Analyzer 입력", output)
        self.assertEqual((self.root / report).read_bytes(), before)
        self.playwright.assert_not_called()

    def test_approval_requires_current_detection_inputs(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        for name in (qa_agent.REQUIREMENTS, qa_agent.TRACEABILITY, qa_agent.IMPACT_REPORT):
            with self.subTest(name=name):
                original = (self.root / name).read_bytes()
                (self.root / name).write_bytes(original + b"\n")
                code, _, errors = self.invoke("approve", "--confirm")
                self.assertEqual(code, 2)
                self.assertIn(name, errors)
                self.assertFalse((self.root / qa_agent.APPROVAL_MANIFEST).exists())
                (self.root / name).write_bytes(original)

    def test_approval_rejects_mismatched_direct_tc(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        self.ai["direct_tests"] = [{"tc_id": INDIRECT}]
        self.write_json(qa_agent.AI_REPORT, self.ai)
        code, _, errors = self.invoke("approve", "--confirm")
        self.assertEqual(code, 2)
        self.assertIn("ai-impact-analysis.json.direct_tests", errors)

    def test_approval_rejects_ai_review_of_stale_rule_values(self):
        self.assertEqual(self.invoke("detect")[0], 0)
        self.ai["changed_rules"][0]["after"] = "최대 4회"
        self.write_json(qa_agent.AI_REPORT, self.ai)
        code, _, errors = self.invoke("approve", "--confirm")
        self.assertEqual(code, 2)
        self.assertIn("규칙 변경 내용", errors)
        self.assertFalse((self.root / qa_agent.APPROVAL_MANIFEST).exists())

    def test_non_rule_text_change_flags_additional_review(self):
        self.write(qa_agent.REQUIREMENTS, BEFORE + "\n기본 테스트 데이터 변경\n")
        code, output, errors = self.invoke("detect")
        self.assertEqual((code, errors), (0, ""))
        self.assertIn("추가 검토", output)
        self.assertTrue(self.read_json(qa_agent.CHANGE_CONTEXT)["additional_review_required"])
        self.assertEqual(self.read_json(qa_agent.IMPACT_REPORT)["changes"], [])

    def test_windows_line_endings_alone_do_not_trigger_additional_review(self):
        self.write(qa_agent.REQUIREMENTS, BEFORE.replace("\n", "\r\n"))
        self.assertEqual(self.invoke("detect")[0], 0)
        self.assertFalse(self.read_json(qa_agent.CHANGE_CONTEXT)["requirement_content_changed"])


if __name__ == "__main__":
    unittest.main()
