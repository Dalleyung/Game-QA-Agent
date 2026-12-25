import json
import re
import subprocess
from pathlib import Path

# 프로젝트 기준 경로
ROOT = Path(__file__).resolve().parents[1]

REQUIREMENT_FILE = "requirements/dungeon-entry.md"
TRACEABILITY_FILE = ROOT / "qa" / "traceability.json"
REPORT_FILE = ROOT / "artifacts" / "impact-report.json"


def get_previous_requirements():
    """Git에 마지막으로 커밋된 기획서 읽기"""

    result = subprocess.run(
        ["git", "show", f"HEAD:{REQUIREMENT_FILE}"],
        cwd=ROOT,
        capture_output=True,
        check=True
    )

    return result.stdout.decode("utf-8-sig")


def parse_rules(content):
    """기획서에서 규칙 ID와 규칙 내용 추출"""

    pattern = r"^\s*-\s*(DNG-R\d{3})\s*:\s*(.+)$"
    rules = {}

    for rule_id, description in re.findall(
        pattern, content, re.MULTILINE
    ):
        if rule_id in rules:
            raise ValueError(f"중복 규칙 ID: {rule_id}")

        rules[rule_id] = description.strip()

    if not rules:
        raise ValueError("기획서에서 규칙을 찾을 수 없습니다.")

    return rules


def detect_changes(previous, current):
    """추가, 삭제, 수정된 규칙 식별"""

    changes = []

    for rule_id in sorted(previous.keys() | current.keys()):

        old = previous.get(rule_id)
        new = current.get(rule_id)

        if old == new:
            continue

        if old is None:
            change_type = "ADDED"
        elif new is None:
            change_type = "DELETED"
        else:
            change_type = "MODIFIED"

        changes.append({
            "rule_id": rule_id,
            "change_type": change_type,
            "before": old,
            "after": new
        })

    return changes


def select_tests(changes, traceability):
    """변경된 규칙과 직접 연결된 테스트 선정"""

    selected_tests = set()
    unmapped_rules = []

    for change in changes:
        rule_id = change["rule_id"]
        tests = traceability.get(rule_id, [])

        if not tests:
            unmapped_rules.append(rule_id)

        selected_tests.update(tests)

    return sorted(selected_tests), unmapped_rules


def main():

    # 기존 기획서와 현재 기획서 읽기
    previous = parse_rules(get_previous_requirements())

    current = parse_rules(
        (ROOT / REQUIREMENT_FILE).read_text(
            encoding="utf-8-sig"
        )
    )

    # 규칙 변경 감지
    changes = detect_changes(previous, current)

    # 추적성 데이터 읽기
    traceability = json.loads(
        TRACEABILITY_FILE.read_text(encoding="utf-8-sig")
    )

    # 직접 연관된 테스트 선정
    selected_tests, unmapped_rules = select_tests(
        changes, traceability
    )

    # 분석 결과 구성
    report = {
        "scope": "direct_impact_only",
        "changed_rule_count": len(changes),
        "changes": changes,
        "selected_tests": selected_tests,
        "unmapped_rules": unmapped_rules,
        "review_required": bool(changes)
    }

    # 결과 JSON 저장
    REPORT_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    REPORT_FILE.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    # 터미널 결과 출력
    print("=== 기획서 변경 감지 결과 ===")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\n보고서 저장: {REPORT_FILE}")


if __name__ == "__main__":
    main()