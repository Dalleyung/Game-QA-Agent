"""Unit tests for the regression runner, using a mocked Playwright process."""

import io
import json
import re
import shlex
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from qa import run_regression as runner


DIRECT = "DNG-TC-010"
INDIRECT = "DNG-TC-002"
UNMAPPED = "DNG-TC-003"


def case(tc_id, outcome="expected", status="passed", error=None, *, project="chromium"):
    attempts = []
    if status is not None:
        attempts.append({"status": status, "errors": [{"message": error}] if error else []})
    return {
        "title": f"{tc_id} 테스트",
        "tests": [{"projectName": project, "status": outcome, "results": attempts}],
    }


class RegressionRunnerTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        self.run_dir = self.root / "artifacts" / "runs" / "sample"
        self.impact = {
            "changes": [{"rule_id": "DNG-R001"}],
            "selected_tests": [DIRECT, DIRECT],
            "unmapped_rules": [],
        }
        self.ai = {
            "changed_rules": [{"rule_id": "DNG-R001"}],
            "direct_tests": [{"tc_id": DIRECT}],
            "indirect_tests": [{"tc_ids": [DIRECT, INDIRECT, INDIRECT]}],
        }
        self.write_json("artifacts/impact-report.json", self.impact)
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.write_json("artifacts/evaluation-report.json", {"verdict": "APPROVED"})
        self.write_json("qa/traceability.json", {"DNG-R001": [DIRECT], "DNG-R002": [INDIRECT]})
        spec_path = self.root / runner.SPEC
        spec_path.parent.mkdir(parents=True)
        spec_path.write_text(
            "".join(f"test('{tc_id} 테스트', () => {{}});\n" for tc_id in (DIRECT, INDIRECT, UNMAPPED)),
            encoding="utf-8",
        )
        cli_path = self.root / runner.PLAYWRIGHT_CLI
        cli_path.parent.mkdir(parents=True)
        cli_path.touch()

        node = patch.object(runner.shutil, "which", return_value="local-node")
        process = patch.object(runner.subprocess, "run")
        self.node = node.start()
        self.process = process.start()
        self.addCleanup(process.stop)
        self.addCleanup(node.stop)

    def write_json(self, path, data):
        destination = self.root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def invoke(self, scope="direct", run_id="sample", dry_run=False):
        stdout = io.StringIO()
        stderr = io.StringIO()
        arguments = ["--scope", scope, "--run-id", run_id]
        if dry_run:
            arguments.append("--dry-run")
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = runner.main(arguments, root=self.root)
        return code, stdout.getvalue(), stderr.getvalue()

    def mock_report(self, *specs, return_code=0, errors=()):
        def run(command, *, cwd, env, check):
            report = {
                "suites": [{"suites": [{"specs": list(specs)}]}],
                "stats": {"duration": 123.5},
                "errors": [{"message": message} for message in errors],
            }
            Path(env["PLAYWRIGHT_JSON_OUTPUT_FILE"]).write_text(
                json.dumps(report, ensure_ascii=False), encoding="utf-8"
            )
            return subprocess.CompletedProcess(command, return_code)

        self.process.side_effect = run

    def summary(self):
        return json.loads((self.run_dir / "run-summary.json").read_text(encoding="utf-8"))

    def assert_preflight_error(self, text, **options):
        code, _, error = self.invoke(**options)
        self.assertEqual(code, 2)
        self.assertIn(text, error)
        self.process.assert_not_called()
        self.assertFalse(self.run_dir.exists())

    def test_dry_run_prints_scope_and_full_command_without_side_effects(self):
        for scope, selected in (("direct", [DIRECT]), ("regression", [INDIRECT, DIRECT])):
            with self.subTest(scope=scope):
                code, output, error = self.invoke(scope, dry_run=True)
                self.assertEqual((code, error), (0, ""))
                self.assertIn(f"선택된 TC ({scope}): {', '.join(selected)}", output)
                self.assertIn("--trace=retain-on-failure", output)
                self.assertIn("PLAYWRIGHT_JSON_OUTPUT_FILE", output)
        self.process.assert_not_called()
        self.node.assert_not_called()
        self.assertFalse(self.run_dir.parent.exists())

    def test_dry_run_quotes_paths_and_grep_for_each_platform(self):
        variables = {"PLAYWRIGHT_JSON_OUTPUT_FILE": "folder's space/playwright.json"}
        command = ["node", "--grep", r"\b(?:DNG-TC-001|DNG-TC-010)(?=\s|$)"]
        output = io.StringIO()
        with patch.object(runner.os, "name", "posix"), redirect_stdout(output):
            runner.print_command(command, variables)
        self.assertEqual(
            shlex.split(output.getvalue()),
            ["PLAYWRIGHT_JSON_OUTPUT_FILE=folder's space/playwright.json", *command],
        )
        output = io.StringIO()
        with patch.object(runner.os, "name", "nt"), redirect_stdout(output):
            runner.print_command(command, variables)
        self.assertEqual(output.getvalue().splitlines(), [
            "$env:PLAYWRIGHT_JSON_OUTPUT_FILE = 'folder''s space/playwright.json'",
            f"& 'node' '--grep' '{command[-1]}'",
        ])

    def test_direct_scope_uses_deduplicated_traceability_for_all_changed_rules(self):
        self.impact["changes"].append({"rule_id": "DNG-R002"})
        self.impact["selected_tests"].append(INDIRECT)
        self.ai["changed_rules"].append({"rule_id": "DNG-R002"})
        self.ai["direct_tests"].append({"tc_id": INDIRECT})
        self.write_json("qa/traceability.json", {"DNG-R001": [DIRECT], "DNG-R002": [DIRECT, INDIRECT]})
        self.write_json("artifacts/impact-report.json", self.impact)
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assertEqual(runner.select_tests(self.root, "direct"), [INDIRECT, DIRECT])

    def test_impact_selected_tests_must_match_traceability(self):
        self.impact["selected_tests"] = [INDIRECT]
        self.write_json("artifacts/impact-report.json", self.impact)
        self.assert_preflight_error(f"누락 {DIRECT}, 추가 {INDIRECT}", dry_run=True)

    def test_ai_direct_tests_must_match_traceability(self):
        self.ai["direct_tests"].append({"tc_id": INDIRECT})
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assert_preflight_error("ai-impact-analysis.json.direct_tests가 추적성 기반", scope="regression")

    def test_agreeing_reports_cannot_add_a_test_outside_changed_rule_mappings(self):
        self.impact["selected_tests"].append(INDIRECT)
        self.ai["direct_tests"].append({"tc_id": INDIRECT})
        self.write_json("artifacts/impact-report.json", self.impact)
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assert_preflight_error(f"누락 없음, 추가 {INDIRECT}")

    def test_matching_traceability_and_reports_cannot_select_an_undeclared_tc(self):
        unknown = "DNG-TC-999"
        self.impact["selected_tests"] = [unknown]
        self.ai["direct_tests"] = [{"tc_id": unknown}]
        self.write_json("qa/traceability.json", {"DNG-R001": [unknown]})
        self.write_json("artifacts/impact-report.json", self.impact)
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assert_preflight_error(f"존재하지 않는 TC ID가 있습니다. {unknown}")

    def test_unknown_indirect_id_is_rejected_in_both_scopes(self):
        self.ai["indirect_tests"] = [{"tc_ids": ["DNG-TC-999"]}]
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        for scope in ("direct", "regression"):
            with self.subTest(scope=scope):
                self.assert_preflight_error("존재하지 않는 TC ID", scope=scope)

    def test_indirect_tc_must_be_traceable(self):
        self.ai["indirect_tests"] = [{"tc_ids": [UNMAPPED]}]
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assert_preflight_error(f"추적성 매핑이 없는 TC ID가 있습니다. {UNMAPPED}", scope="regression")

    def test_success_preserves_artifacts_and_uses_local_chromium_command(self):
        input_paths = (
            "artifacts/impact-report.json",
            "artifacts/ai-impact-analysis.json",
            "artifacts/evaluation-report.json",
            "qa/traceability.json",
        )
        before = [(self.root / path).read_bytes() for path in input_paths]
        self.mock_report(case(DIRECT), case(INDIRECT))
        code, _, error = self.invoke("regression")
        self.assertEqual((code, error), (0, ""))
        command = self.process.call_args.args[0]
        self.assertEqual(command[:4], ["local-node", runner.PLAYWRIGHT_CLI, "test", runner.SPEC])
        for flag in (
            "--project=chromium", "--workers=1", "--retries=0", "--reporter=list,json",
            "--trace=retain-on-failure",
        ):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--output") + 1], str(self.run_dir / "test-results"))
        grep = command[command.index("--grep") + 1]
        self.assertIsNotNone(re.search(grep, f"chromium test file {DIRECT} 설명"))
        self.assertIsNone(re.search(grep, f"chromium test file {DIRECT}0 설명"))
        self.assertIsNone(re.search(grep, f"chromium test file X{DIRECT} 설명"))
        self.assertEqual(self.process.call_args.kwargs["cwd"], self.root)
        env = self.process.call_args.kwargs["env"]
        self.assertEqual(env["PLAYWRIGHT_LAST_RUN_OUTPUT_FILE"], str(self.run_dir / "test-results" / ".last-run.json"))
        summary = self.summary()
        self.assertEqual(summary["run_id"], "sample")
        self.assertEqual(summary["scope"], "regression")
        self.assertEqual(summary["selected_tc_ids"], [INDIRECT, DIRECT])
        self.assertEqual(summary["executed_tc_ids"], [INDIRECT, DIRECT])
        self.assertEqual(summary["execution_counts"], {INDIRECT: 1, DIRECT: 1})
        self.assertEqual(summary["duplicate_tc_ids"], [])
        self.assertEqual(summary["total_tests"], 2)
        self.assertEqual(summary["counts"], {"PASS": 2, "FAIL": 0, "SKIP": 0, "Flaky": 0})
        self.assertEqual(summary["duration_ms"], 123.5)
        self.assertEqual(summary["status"], "PASS")
        for path in summary["paths"].values():
            self.assertTrue((self.root / path).exists())
        self.assertEqual([(self.root / path).read_bytes() for path in input_paths], before)

    def test_assertion_failure_returns_one(self):
        self.mock_report(case(DIRECT, "unexpected", "failed", "expect(locator).toHaveText()"), return_code=1)
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.summary()["status"], "FAIL")
        self.assertEqual(self.summary()["counts"]["FAIL"], 1)

    def test_expected_failure_is_not_a_pass(self):
        self.mock_report(case(DIRECT, "expected", "failed"))
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.summary()["counts"]["FAIL"], 1)

    def test_flaky_result_is_counted_but_multiple_attempts_are_rejected(self):
        flaky = case(DIRECT, "flaky", "passed")
        flaky["tests"][0]["results"].insert(0, {"status": "failed"})
        self.mock_report(flaky)
        self.assertEqual(self.invoke()[0], 2)
        self.assertEqual(self.summary()["counts"]["Flaky"], 1)
        self.assertEqual(self.summary()["execution_counts"], {DIRECT: 2})
        self.assertEqual(self.summary()["duplicate_tc_ids"], [DIRECT])

    def test_duplicate_specs_with_the_same_tc_cannot_pass(self):
        self.mock_report(case(DIRECT), case(DIRECT))
        code, _, error = self.invoke()
        self.assertEqual(code, 2)
        self.assertIn(f"중복 실행 결과가 보고된 TC: {DIRECT}", error)
        self.assertIn("선정 1건, 결과 2건, 실제 실행 2회", error)
        self.assertEqual(self.summary()["total_tests"], 2)

    def test_duplicate_can_mask_missing_tc_when_result_count_matches(self):
        spec = case(DIRECT)
        spec["tests"].extend(case(DIRECT)["tests"])
        self.mock_report(spec)
        self.assertEqual(self.invoke("regression")[0], 2)
        self.assertEqual(self.summary()["total_tests"], 2)
        self.assertEqual(self.summary()["missing_tc_ids"], [INDIRECT])
        self.assertEqual(self.summary()["duplicate_tc_ids"], [DIRECT])

    def test_non_chromium_result_cannot_pass_even_with_correct_ids_and_count(self):
        self.mock_report(case(DIRECT), case(INDIRECT, project="firefox"))
        code, _, error = self.invoke("regression")
        self.assertEqual(code, 2)
        self.assertIn(f"{INDIRECT}의 프로젝트가 Chromium이 아닙니다. projectName='firefox'", error)
        self.assertEqual(self.summary()["executed_tc_ids"], [INDIRECT, DIRECT])

    def test_missing_project_name_cannot_pass(self):
        spec = case(DIRECT)
        del spec["tests"][0]["projectName"]
        self.mock_report(spec)
        code, _, error = self.invoke()
        self.assertEqual(code, 2)
        self.assertIn("projectName=None", error)

    def test_missing_selected_test_cannot_pass(self):
        self.mock_report(case(DIRECT))
        code, _, error = self.invoke("regression")
        self.assertEqual(code, 2)
        self.assertIn(INDIRECT, error)
        self.assertIn("선정 2건, 결과 1건, 실제 실행 1회", error)
        self.assertEqual(self.summary()["missing_tc_ids"], [INDIRECT])

    def test_skipped_test_is_counted_but_not_executed(self):
        self.mock_report(case(DIRECT, "skipped", "skipped"))
        self.assertEqual(self.invoke()[0], 2)
        self.assertEqual(self.summary()["counts"]["SKIP"], 1)
        self.assertEqual(self.summary()["executed_tc_ids"], [])

    def test_unexpected_executed_test_cannot_pass(self):
        self.mock_report(case(DIRECT), case(INDIRECT))
        self.assertEqual(self.invoke()[0], 2)
        self.assertEqual(self.summary()["unexpected_tc_ids"], [INDIRECT])

    def test_runner_error_report_is_an_environment_error(self):
        self.mock_report(return_code=1, errors=["No tests found"])
        code, _, error = self.invoke()
        self.assertEqual(code, 2)
        self.assertIn("No tests found", error)
        self.assertEqual(self.summary()["total_tests"], 0)

    def test_browser_launch_failure_is_an_environment_error(self):
        self.mock_report(case(DIRECT, "unexpected", "failed", "browserType.launch: Executable doesn't exist"), return_code=1)
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("browserType.launch", self.summary()["errors"][0])

    def test_missing_playwright_report_still_writes_error_summary(self):
        self.process.return_value = subprocess.CompletedProcess([], 1)
        code, _, error = self.invoke()
        self.assertEqual(code, 2)
        self.assertIn("playwright.json", error)
        self.assertFalse(self.summary()["playwright_report_available"])
        self.assertIsNone(self.summary()["total_tests"])

    def test_corrupt_playwright_report_cannot_pass(self):
        def run(command, *, cwd, env, check):
            Path(env["PLAYWRIGHT_JSON_OUTPUT_FILE"]).write_text("{ invalid", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        self.process.side_effect = run
        code, _, error = self.invoke()
        self.assertEqual(code, 2)
        self.assertIn("잘못된 JSON", error)
        self.assertEqual(self.summary()["status"], "ERROR")

    def test_missing_or_corrupt_input_is_rejected(self):
        for relative in (
            "artifacts/impact-report.json",
            "artifacts/ai-impact-analysis.json",
            "artifacts/evaluation-report.json",
            "qa/traceability.json",
        ):
            with self.subTest(path=relative):
                path = self.root / relative
                original = path.read_bytes()
                path.unlink()
                self.assert_preflight_error(relative.split("/")[-1])
                path.write_text("{ invalid", encoding="utf-8")
                self.assert_preflight_error("잘못된 JSON")
                path.write_bytes(original)

    def test_invalid_report_shape_is_rejected(self):
        self.ai["direct_tests"] = {"tc_id": DIRECT}
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assert_preflight_error("ai-impact-analysis.json.direct_tests")

    def test_unapproved_evaluator_is_rejected_even_in_dry_run(self):
        self.write_json("artifacts/evaluation-report.json", {"verdict": "REJECTED"})
        self.assert_preflight_error("REJECTED", dry_run=True)

    def test_unmapped_rule_flag_blocks_launch(self):
        self.impact["unmapped_rules"] = ["DNG-R003"]
        self.write_json("artifacts/impact-report.json", self.impact)
        self.assert_preflight_error("DNG-R003")

    def test_changed_rule_mapping_is_required_in_both_reports(self):
        self.write_json("qa/traceability.json", {"DNG-R001": []})
        self.ai["changed_rules"].append({"rule_id": "DNG-R004"})
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assert_preflight_error("DNG-R001, DNG-R004")

    def test_empty_selection_blocks_launch(self):
        self.impact["changes"] = []
        self.impact["selected_tests"] = []
        self.ai["changed_rules"] = []
        self.ai["direct_tests"] = []
        self.write_json("artifacts/impact-report.json", self.impact)
        self.write_json("artifacts/ai-impact-analysis.json", self.ai)
        self.assert_preflight_error("선택된 테스트가 없습니다")

    def test_missing_local_dependencies_block_launch(self):
        self.node.return_value = None
        self.assert_preflight_error("Node.js")
        self.node.return_value = "local-node"
        (self.root / runner.PLAYWRIGHT_CLI).unlink()
        self.assert_preflight_error("로컬 Playwright")

    def test_run_id_cannot_escape_output_directory(self):
        for run_id in ("../outside", "a/b", "a\\b", "CON.txt", "end."):
            with self.subTest(run_id=run_id):
                self.assert_preflight_error("run-id", run_id=run_id)

    def test_existing_run_is_not_overwritten(self):
        self.write_json("artifacts/runs/sample/playwright.json", {"existing": True})
        original = (self.run_dir / "playwright.json").read_bytes()
        code, _, error = self.invoke()
        self.assertEqual(code, 2)
        self.assertIn("이미 존재하는 run-id", error)
        self.assertEqual((self.run_dir / "playwright.json").read_bytes(), original)
        self.assertFalse((self.run_dir / "run-summary.json").exists())
        self.process.assert_not_called()


if __name__ == "__main__":
    unittest.main()
