"""Detect dungeon requirement changes, record approval, and run approved tests."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from qa import change_detector, run_regression
from qa.run_regression import RunError, read_object


ROOT = Path(__file__).resolve().parent
REQUIREMENTS = change_detector.REQUIREMENT_FILE
TRACEABILITY = "qa/traceability.json"
IMPACT_REPORT = "artifacts/impact-report.json"
AI_REPORT = "artifacts/ai-impact-analysis.json"
EVALUATION_REPORT = "artifacts/evaluation-report.json"
CHANGE_CONTEXT = "artifacts/change-context.json"
APPROVAL_MANIFEST = "artifacts/approval-manifest.json"
DETECTION_FILES = (REQUIREMENTS, TRACEABILITY, IMPACT_REPORT)
APPROVAL_FILES = (
    REQUIREMENTS,
    "specs/game/dungeon-entry-test-plan.md",
    TRACEABILITY,
    run_regression.SPEC,
    IMPACT_REPORT,
    AI_REPORT,
    EVALUATION_REPORT,
    CHANGE_CONTEXT,
)


def git_output(root, *args):
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, check=False)
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RunError(f"Git 기준을 읽을 수 없습니다. git {args[0]} ({message})")
    return result.stdout


def git_head(root):
    return git_output(root, "rev-parse", "--verify", "HEAD").decode("ascii").strip()


def resolve_base(root, ref):
    try:
        commit = git_output(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    except RunError as error:
        raise RunError(f"기준 Git 참조 {ref!r}를 커밋으로 확인할 수 없습니다. {error}") from error
    return commit.decode("ascii").strip()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def file_hashes(root, paths):
    return {path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in paths}


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_record(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def check_snapshot(record, head_commit, hashes, label):
    base_commit = record.get("base_commit")
    if not isinstance(base_commit, str) or not base_commit:
        raise RunError(f"{label}의 비교 기준 커밋 기록이 유효하지 않습니다.")
    recorded_head = record.get("head_commit")
    if "head_commit" not in record and "base_ref" not in record:
        # Records created before --base always used HEAD as the comparison base.
        recorded_head = base_commit
    if recorded_head != head_commit:
        raise RunError(f"{label}에 기록된 HEAD와 현재 HEAD가 다릅니다.")

    recorded_hashes = record.get("sha256")
    if not isinstance(recorded_hashes, dict) or recorded_hashes.keys() != hashes.keys():
        raise RunError(f"{label}의 SHA-256 기록에 필요한 파일 목록이 올바르지 않습니다.")
    changed = [path for path, digest in hashes.items() if recorded_hashes[path] != digest]
    if changed:
        raise RunError(f"{label} 이후 내용이 변경된 파일이 있습니다. {', '.join(changed)}")


def detect(root, base=None):
    head_commit = git_head(root)
    base_commit = head_commit if base is None else resolve_base(root, base)
    previous = git_output(root, "show", f"{base_commit}:{REQUIREMENTS}").decode("utf-8-sig")
    sources = {path: (root / path).read_bytes() for path in (REQUIREMENTS, TRACEABILITY)}
    current = sources[REQUIREMENTS].decode("utf-8-sig")
    traceability = run_regression.require_object(
        json.loads(sources[TRACEABILITY].decode("utf-8-sig")), TRACEABILITY
    )
    traceability = {
        rule_id: run_regression.read_ids(tc_ids, run_regression.TC_ID, f"{TRACEABILITY}.{rule_id}")
        for rule_id, tc_ids in traceability.items()
    }
    changes = change_detector.detect_changes(
        change_detector.parse_rules(previous), change_detector.parse_rules(current)
    )
    selected, unmapped = change_detector.select_tests(changes, traceability)
    # Treat Windows checkout line endings as equivalent when comparing text to Git.
    content_changed = previous.replace("\r\n", "\n") != current.replace("\r\n", "\n")
    additional_review = content_changed and not changes
    report = {
        "scope": "direct_impact_only",
        "changed_rule_count": len(changes),
        "changes": changes,
        "selected_tests": selected,
        "unmapped_rules": unmapped,
        "review_required": bool(changes) or additional_review,
    }
    report_data = json_bytes(report)
    hashes = {path: hashlib.sha256(data).hexdigest() for path, data in sources.items()}
    context = {
        "base_ref": "HEAD" if base is None else base,
        "base_commit": base_commit,
        "head_commit": head_commit,
        "detected_at": utc_now(),
        "sha256": hashes,
        "requirement_content_changed": content_changed,
        "additional_review_required": additional_review,
        "changed_rule_ids": [change["rule_id"] for change in changes],
        "selected_tc_ids": selected,
    }
    check_snapshot(context, git_head(root), file_hashes(root, sources), "변경 감지 시작 시점")
    hashes[IMPACT_REPORT] = hashlib.sha256(report_data).hexdigest()
    write_record(root / IMPACT_REPORT, report_data)
    write_record(root / CHANGE_CONTEXT, json_bytes(context))
    print(f"비교 기준 Git 커밋 {base_commit} ({context['base_ref']})")
    print(f"감지 시점 HEAD {head_commit}")
    for change in changes:
        print(f"{change['rule_id']} ({change['change_type']}) {change['before']} → {change['after']}")
    print(f"직접 영향 TC: {', '.join(selected) or '없음'}")
    if unmapped:
        print(f"매핑되지 않은 변경 규칙: {', '.join(unmapped)}")
    if additional_review:
        print("규칙 ID의 내용 변경 없이 기획서 본문이 변경됐습니다. 추가 검토가 필요합니다.")
    print(f"변경 감지 기록 {root / CHANGE_CONTEXT}")
    return 0


def approve(root, confirm):
    if not confirm:
        raise RunError("기획서와 AI 검수 결과를 확인한 후 approve --confirm으로 승인해 주세요.")

    head_commit = git_head(root)
    hashes = file_hashes(root, APPROVAL_FILES)
    context = read_object(root / CHANGE_CONTEXT)
    check_snapshot(context, head_commit, {path: hashes[path] for path in DETECTION_FILES}, "변경 감지")
    # Reuse the runner's verdict, mapping, declared TC and report selection checks.
    run_regression.select_tests(root, "regression")

    impact = read_object(root / IMPACT_REPORT)
    ai = read_object(root / AI_REPORT)
    fields = ("rule_id", "change_type", "before", "after")
    direct_changes = sorted(
        (tuple(change.get(field) for field in fields) for change in impact["changes"]),
        key=lambda change: change[0],
    )
    ai_changes = sorted(
        (tuple(change.get(field) for field in fields) for change in ai["changed_rules"]),
        key=lambda change: change[0],
    )
    if direct_changes != ai_changes:
        raise RunError("AI 영향 분석의 규칙 변경 내용이 현재 변경 감지 결과와 일치하지 않습니다.")

    approval = {
        "approved": True,
        "approved_at": utc_now(),
        "base_ref": context.get("base_ref", "HEAD"),
        "base_commit": context["base_commit"],
        "head_commit": head_commit,
        "sha256": hashes,
    }
    check_snapshot(approval, git_head(root), file_hashes(root, APPROVAL_FILES), "승인 검증 시작 시점")
    write_record(root / APPROVAL_MANIFEST, json_bytes(approval))
    print(f"사람 승인 기록 {root / APPROVAL_MANIFEST}")
    return 0


def validate_approval(root):
    manifest = read_object(root / APPROVAL_MANIFEST)
    approved_at = manifest.get("approved_at")
    if manifest.get("approved") is not True or not isinstance(approved_at, str):
        raise RunError("사람 승인 기록이 유효하지 않습니다.")
    try:
        approved_time = datetime.fromisoformat(approved_at)
    except ValueError as error:
        raise RunError("승인 시간이 유효하지 않습니다.") from error
    if approved_time.utcoffset() is None:
        raise RunError("승인 시간에 시간대가 없습니다.")
    check_snapshot(manifest, git_head(root), file_hashes(root, APPROVAL_FILES), "사람 승인")


def run(root, scope, run_id):
    try:
        validate_approval(root)
    except (RunError, OSError, ValueError) as error:
        raise RunError(
            f"{error}\n변경 감지와 AI 재검수를 마친 후 python qa_agent.py approve --confirm으로 다시 승인해 주세요."
        ) from error

    run_dir = run_regression.run_directory(root, run_id)
    code = run_regression.main(["--scope", scope, "--run-id", run_id], root=root)
    report = run_dir / "playwright.json"
    if report.is_file():
        print(f"Result Analyzer 입력 {report}")
    return code


def main(argv=None, *, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    detect_parser = commands.add_parser("detect")
    detect_parser.add_argument("--base", help="비교 기준 Git 태그, 커밋 SHA 또는 브랜치 (기본값 HEAD)")
    approval_parser = commands.add_parser("approve")
    approval_parser.add_argument("--confirm", action="store_true")
    run_parser = commands.add_parser("run")
    run_parser.add_argument("--scope", choices=("direct", "regression"), required=True)
    run_parser.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "detect":
            return detect(root, args.base)
        if args.command == "approve":
            return approve(root, args.confirm)
        return run(root, args.scope, args.run_id)
    except (RunError, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
