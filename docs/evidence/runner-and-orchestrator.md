# 자동 실행 모듈과 Orchestrator 검증

## 기록된 실행

| 실행 ID | 범위 | 선정 및 실제 실행 | PASS | FAIL | SKIP | Flaky | 소요 시간 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `v11-direct` | 직접 영향 | `DNG-TC-010` | 1 | 0 | 0 | 0 | 0.789초 |
| `v11-regression` | 직접·간접 영향 | `DNG-TC-001`~`DNG-TC-010` | 10 | 0 | 0 | 0 | 2.480초 |
| `orchestrator-regression` | 승인 후 전체 회귀 | `DNG-TC-001`~`DNG-TC-010` | 10 | 0 | 0 | 0 | 2.563초 |

세 실행 모두 선정 TC와 실행 TC가 일치했다. 모든 TC의 실행 횟수는 각각 1회였고, 중복·누락·범위 외 결과는 0건이었다.

## 승인과 실행 검증

Orchestrator 단위 테스트는 변경 감지, Evaluator `APPROVED` 확인, 사람의 명시적 승인, 승인된 입력으로의 실행을 검증한다. 승인 이후 기획서·테스트·보고서가 수정되거나 현재 Git HEAD가 바뀌면 실행을 차단한다. 기존 실행 ID를 다시 사용할 때 이전 결과도 보존한다. Git 태그·커밋·브랜치 기준으로 감지할 때에는 비교 기준 커밋과 감지 시점의 HEAD를 따로 기록한다.

단위 테스트의 Playwright 프로세스는 모의 처리된다. 위 표는 별도로 보존된 실제 Chromium 실행 요약이다. 승인 매니페스트와 파일 해시는 로컬 실행 상태에 속하므로 공개 자료에는 실행 결과와 검증 범위만 담았다.

**원천 기록** `v11-direct`, `v11-regression`, `orchestrator-regression`의 `run-summary.json`과 [Orchestrator 단위 테스트](../../qa/test_qa_agent.py).
