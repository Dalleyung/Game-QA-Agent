"""Run the approved dungeon entry tests with the project's local Playwright."""

import argparse
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = "tests/game/dungeon-entry.spec.ts"
PLAYWRIGHT_CLI = "node_modules/@playwright/test/cli.js"
TC_ID = r"DNG-TC-[0-9]{3}"
RULE_ID = r"DNG-R[0-9]{3}"
ENVIRONMENT_ERRORS = (
    "browsertype.launch:",
    "host system is missing dependencies",
    "net::err_connection_refused",
    "net::err_connection_reset",
    "net::err_connection_timed_out",
)


class RunError(Exception):
    """Invalid input or a test runner error."""


def read_object(path):
    try:
        with path.open(encoding="utf-8-sig") as file:
            data = json.load(file)
    except FileNotFoundError as error:
        raise RunError(f"파일이 없습니다. {path}") from error
    except ValueError as error:
        raise RunError(f"잘못된 JSON 파일입니다. {path} ({error})") from error
    except OSError as error:
        raise RunError(f"파일을 읽을 수 없습니다. {path} ({error})") from error
    return require_object(data, str(path))


def require_object(value, field):
    if not isinstance(value, dict):
        raise RunError(f"JSON 객체가 필요합니다. {field}")
    return value


def require_list(value, field):
    if not isinstance(value, list):
        raise RunError(f"JSON 배열이 필요합니다. {field}")
    return value


def require_id(value, pattern, field):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise RunError(f"{field}의 ID 형식이 잘못됐습니다. {value!r}")
    return value


def read_ids(value, pattern, field):
    return {require_id(item, pattern, field) for item in require_list(value, field)}


def changed_rules(report, key, field):
    return {
        require_id(require_object(change, field).get("rule_id"), RULE_ID, field)
        for change in require_list(report.get(key), field)
    }


def spec_tc_ids(path):
    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise RunError(f"테스트 파일을 읽을 수 없습니다. {path} ({error})") from error

    # The dungeon spec declares case IDs at the start of literal test titles.
    declaration = rf"""^\s*test(?:\.(?:only|skip|fixme|fail))?\s*\(\s*['"`]({TC_ID})(?=\s|['"`])"""
    return set(re.findall(declaration, source, re.MULTILINE))


def select_tests(root, scope):
    artifacts = root / "artifacts"
    impact = read_object(artifacts / "impact-report.json")
    ai = read_object(artifacts / "ai-impact-analysis.json")
    evaluation = read_object(artifacts / "evaluation-report.json")
    traceability = read_object(root / "qa" / "traceability.json")

    verdict = evaluation.get("verdict")
    if verdict != "APPROVED":
        raise RunError(f"evaluation-report.json의 판정이 APPROVED여야 합니다. 현재 값 {verdict!r}")

    mapped_by_rule = {
        rule_id: read_ids(tc_ids, TC_ID, f"traceability.json.{rule_id}")
        for rule_id, tc_ids in traceability.items()
    }
    impact_rules = changed_rules(impact, "changes", "impact-report.json.changes")
    ai_rules = changed_rules(ai, "changed_rules", "ai-impact-analysis.json.changed_rules")
    unmapped = read_ids(
        impact.get("unmapped_rules"), RULE_ID, "impact-report.json.unmapped_rules"
    )
    unmapped.update(rule_id for rule_id in impact_rules | ai_rules if not mapped_by_rule.get(rule_id))
    if unmapped:
        raise RunError(f"테스트와 매핑되지 않은 변경 규칙이 있습니다. {', '.join(sorted(unmapped))}")

    direct = set().union(*(mapped_by_rule[rule_id] for rule_id in impact_rules))
    impact_field = "impact-report.json.selected_tests"
    reported_direct = read_ids(impact.get("selected_tests"), TC_ID, impact_field)
    direct_field = "ai-impact-analysis.json.direct_tests"
    ai_direct = {
        require_id(require_object(item, direct_field).get("tc_id"), TC_ID, direct_field)
        for item in require_list(ai.get("direct_tests"), direct_field)
    }
    indirect_field = "ai-impact-analysis.json.indirect_tests"
    indirect = set()
    for group in require_list(ai.get("indirect_tests"), indirect_field):
        tc_ids = require_object(group, indirect_field).get("tc_ids")
        indirect.update(read_ids(tc_ids, TC_ID, indirect_field))

    declared = spec_tc_ids(root / SPEC)
    unknown = (direct | reported_direct | ai_direct | indirect) - declared
    if unknown:
        raise RunError(f"{SPEC}에 존재하지 않는 TC ID가 있습니다. {', '.join(sorted(unknown))}")

    for field, reported in ((impact_field, reported_direct), (direct_field, ai_direct)):
        if reported != direct:
            missing = ", ".join(sorted(direct - reported)) or "없음"
            extra = ", ".join(sorted(reported - direct)) or "없음"
            raise RunError(f"{field}가 추적성 기반 직접 영향 TC와 일치하지 않습니다. 누락 {missing}, 추가 {extra}")

    unmapped_tests = indirect - set().union(*mapped_by_rule.values())
    if unmapped_tests:
        raise RunError(f"{indirect_field}에 추적성 매핑이 없는 TC ID가 있습니다. {', '.join(sorted(unmapped_tests))}")

    selected = direct if scope == "direct" else direct | indirect
    if not selected:
        raise RunError(f"{scope} 범위에서 선택된 테스트가 없습니다.")
    return sorted(selected)


def make_command(selected, output_path):
    alternatives = "|".join(re.escape(tc_id) for tc_id in selected)
    grep = rf"\b(?:{alternatives})(?=\s|$)"
    return [
        "node", PLAYWRIGHT_CLI, "test", SPEC,
        "--project=chromium", "--workers=1", "--retries=0",
        "--reporter=list,json", "--trace=retain-on-failure",
        "--output", str(output_path), "--grep", grep,
    ]


def run_directory(root, run_id):
    # Reject path components and device names that Windows does not treat as files.
    windows_device = re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", run_id.split(".")[0], re.I)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id) or run_id.endswith(".") or windows_device:
        raise RunError(f"run-id는 파일 경로로 사용할 수 있는 이름이어야 합니다. {run_id!r}")
    path = root / "artifacts" / "runs" / run_id
    if path.exists() or path.is_symlink():
        raise RunError(f"이미 존재하는 run-id입니다. {path}")
    return path


def print_command(command, variables):
    if os.name == "nt":
        def quote(value):
            return "'" + value.replace("'", "''") + "'"

        for key, value in variables.items():
            print(f"$env:{key} = {quote(value)}")
        print("& " + " ".join(quote(argument) for argument in command))
    else:
        prefix = " ".join(f"{key}={shlex.quote(value)}" for key, value in variables.items())
        print(f"{prefix} {shlex.join(command)}")


def iter_report_tests(suites):
    for suite in require_list(suites, "playwright.json.suites"):
        suite = require_object(suite, "playwright.json.suites[]")
        for spec in require_list(suite.get("specs", []), "playwright.json.specs"):
            spec = require_object(spec, "playwright.json.specs[]")
            title = spec.get("title")
            match = re.match(rf"^({TC_ID})(?=\s|$)", title) if isinstance(title, str) else None
            if not match:
                raise RunError(f"실행 결과의 테스트 제목에서 TC ID를 확인할 수 없습니다. {title!r}")
            for test in require_list(spec.get("tests"), "playwright.json.specs[].tests"):
                yield match.group(1), require_object(test, "playwright.json.tests[]")
        yield from iter_report_tests(suite.get("suites", []))


def error_messages(errors, field):
    for error in require_list(errors, field):
        error = require_object(error, field)
        yield str(error.get("message") or error.get("value") or error.get("stack") or "세부 메시지가 없습니다.")


def analyze_report(report, selected, return_code, summary):
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0, "Flaky": 0}
    reported = Counter()
    executions = Counter()
    duplicate_tc_ids = set()
    diagnostics = [
        f"Playwright 실행 오류: {message}"
        for message in error_messages(report.get("errors"), "playwright.json.errors")
    ]
    for tc_id, test in iter_report_tests(report.get("suites")):
        reported[tc_id] += 1
        project_name = test.get("projectName")
        if project_name != "chromium":
            diagnostics.append(f"{tc_id}의 프로젝트가 Chromium이 아닙니다. projectName={project_name!r}")
        outcome = test.get("status")
        results = require_list(test.get("results"), f"{tc_id}.results")
        if len(results) > 1:
            duplicate_tc_ids.add(tc_id)
        statuses = []
        for result in results:
            result = require_object(result, f"{tc_id}.results[]")
            status = result.get("status")
            if status not in ("passed", "failed", "timedOut", "skipped", "interrupted"):
                raise RunError(f"{tc_id}에 알 수 없는 실행 상태가 있습니다. {status!r}")
            statuses.append(status)
            if status == "interrupted":
                diagnostics.append(f"{tc_id} 실행이 중단됐습니다.")
            for message in error_messages(result.get("errors", []), f"{tc_id}.results[].errors"):
                if any(marker in message.lower() for marker in ENVIRONMENT_ERRORS):
                    diagnostics.append(f"{tc_id} 실행 환경 오류: {message}")

        executions[tc_id] += sum(status != "skipped" for status in statuses)
        if "interrupted" in statuses:
            counts["FAIL"] += 1
        elif outcome == "skipped" and all(status == "skipped" for status in statuses):
            counts["SKIP"] += 1
        elif outcome == "flaky" and statuses:
            counts["Flaky"] += 1
        elif outcome in ("expected", "unexpected") and statuses:
            key = "PASS" if outcome == "expected" and statuses[-1] == "passed" else "FAIL"
            counts[key] += 1
        else:
            raise RunError(f"{tc_id}의 테스트 결과가 불완전합니다. 판정 {outcome!r}, 실행 상태 {statuses!r}")

    stats = require_object(report.get("stats"), "playwright.json.stats")
    duration = stats.get("duration")
    valid_duration = type(duration) is int or (type(duration) is float and math.isfinite(duration))
    if not valid_duration or duration < 0:
        raise RunError("playwright.json.stats.duration에 유효한 밀리초 값이 필요합니다.")

    duplicate_tc_ids.update(tc_id for tc_id, count in reported.items() if count > 1)
    selected_ids = set(selected)
    executed = {tc_id for tc_id, count in executions.items() if count > 0}
    missing = sorted(selected_ids - executed)
    unexpected = sorted(reported.keys() - selected_ids)
    result_count = sum(reported.values())
    execution_count = sum(executions.values())
    summary.update(
        executed_tc_ids=sorted(executed),
        missing_tc_ids=missing,
        unexpected_tc_ids=unexpected,
        duplicate_tc_ids=sorted(duplicate_tc_ids),
        total_tests=result_count,
        execution_counts=dict(sorted(executions.items())),
        counts=counts,
        duration_ms=duration,
    )
    if missing:
        diagnostics.append(f"선택했지만 실행되지 않은 TC: {', '.join(missing)}")
    if unexpected:
        diagnostics.append(f"선택 범위 밖의 결과가 보고된 TC: {', '.join(unexpected)}")
    if duplicate_tc_ids:
        diagnostics.append(f"중복 실행 결과가 보고된 TC: {', '.join(sorted(duplicate_tc_ids))}")
    if result_count != len(selected) or execution_count != len(selected):
        diagnostics.append(
            f"선정된 TC 수와 실행 결과 수가 다릅니다. "
            f"선정 {len(selected)}건, 결과 {result_count}건, 실제 실행 {execution_count}회"
        )
    if return_code not in (0, 1):
        diagnostics.append(f"Playwright가 비정상 종료했습니다. 종료 코드 {return_code}")
    elif return_code == 1 and not (counts["FAIL"] or counts["Flaky"]):
        diagnostics.append("Playwright 종료 코드가 1이며 보고서에 실패한 테스트가 없습니다.")

    summary["errors"] = list(dict.fromkeys(diagnostics))
    if diagnostics:
        return 2
    return 1 if counts["FAIL"] or counts["Flaky"] or counts["SKIP"] else 0


def execute(root, scope, run_id, dry_run):
    selected = select_tests(root, scope)
    run_dir = run_directory(root, run_id)
    report_path = run_dir / "playwright.json"
    output_path = run_dir / "test-results"
    summary_path = run_dir / "run-summary.json"
    variables = {
        "PLAYWRIGHT_JSON_OUTPUT_FILE": str(report_path),
        "PLAYWRIGHT_LAST_RUN_OUTPUT_FILE": str(output_path / ".last-run.json"),
    }
    command = make_command(selected, output_path)
    print(f"선택된 TC ({scope}): {', '.join(selected)}", flush=True)
    if dry_run:
        print_command(command, variables)
        return 0

    node = shutil.which(command[0])
    if not node:
        raise RunError("PATH에서 Node.js 실행 파일을 찾을 수 없습니다.")
    if not (root / PLAYWRIGHT_CLI).is_file():
        raise RunError(f"프로젝트의 로컬 Playwright를 찾을 수 없습니다. {root / PLAYWRIGHT_CLI}")
    command[0] = node
    try:
        run_dir.mkdir(parents=True)
    except FileExistsError as error:
        raise RunError(f"이미 존재하는 run-id입니다. {run_dir}") from error

    summary = {
        "run_id": run_id,
        "scope": scope,
        "selected_tc_ids": selected,
        "executed_tc_ids": [],
        "missing_tc_ids": None,
        "unexpected_tc_ids": None,
        "duplicate_tc_ids": None,
        "total_tests": None,
        "execution_counts": None,
        "counts": {"PASS": None, "FAIL": None, "SKIP": None, "Flaky": None},
        "duration_ms": None,
        "status": "ERROR",
        "playwright_exit_code": None,
        "errors": [],
        "paths": {
            "playwright_json": report_path.relative_to(root).as_posix(),
            "test_results": output_path.relative_to(root).as_posix(),
            "run_summary": summary_path.relative_to(root).as_posix(),
        },
    }
    started = time.monotonic()
    exit_code = 2
    try:
        process = subprocess.run(command, cwd=root, env={**os.environ, **variables}, check=False)
        summary["playwright_exit_code"] = process.returncode
        exit_code = analyze_report(read_object(report_path), selected, process.returncode, summary)
    except (RunError, OSError) as error:
        summary["errors"].append(str(error))
    except KeyboardInterrupt:
        summary["errors"].append("사용자가 Playwright 실행을 중단했습니다.")

    if summary["duration_ms"] is None:
        summary["duration_ms"] = round((time.monotonic() - started) * 1000, 3)
    summary["status"] = ("PASS", "FAIL", "ERROR")[exit_code]
    summary["playwright_report_available"] = report_path.is_file()
    output_path.mkdir(exist_ok=True)
    with summary_path.open("x", encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2)
        file.write("\n")
    for message in summary["errors"]:
        print(message, file=sys.stderr)
    print(f"{summary['status']}  {summary_path}")
    return exit_code


def main(argv=None, *, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("direct", "regression"), required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        return execute(root, args.scope, args.run_id, args.dry_run)
    except (RunError, OSError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
