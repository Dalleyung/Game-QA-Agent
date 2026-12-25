# Game QA Agent

> **AI Agent를 활용한 게임 QA 프로세스 자동화**
>
> 기획서 변경 감지부터 영향받는 테스트 선정, AI 기반 테스트 생성·검수, 회귀 테스트 실행 및 결과 분석까지 연결한 개인 Development QA 프로젝트.

[![Game QA CI](https://github.com/Dalleyung/Game-QA-Agent/actions/workflows/playwright.yml/badge.svg)](https://github.com/Dalleyung/Game-QA-Agent/actions/workflows/playwright.yml)

`Python` · `TypeScript` · `Playwright` · `Codex` · `Git` · `GitHub Actions`

## 핵심 검증 성과

| 검증 항목 | 결과 |
| :--- | :--- |
| 요구사항 추적성 | 기획 규칙 14개와 자동화 TC 10개 연결 |
| 변경 영향 기반 선정 | 직접 영향 TC 1개 / 전체 회귀 TC 10개 |
| 결함 검출 실험 | 수정 전 9 PASS · 1 FAIL → 수정 후 10 PASS |
| 실패 원인 분석 | Assertion 실패 11건을 하나의 구현 불일치 이슈로 통합 |
| Python 단위 테스트 | 로컬 최종 검증 57개 통과 |
| GitHub Actions | 최초 Push CI 성공 · Chromium 10/10 PASS · 결과 Artifact 생성 |

[검증 자료 보기](docs/evidence/) · [GitHub Actions 실행 결과](https://github.com/Dalleyung/Game-QA-Agent/actions)

## 1. 개발 배경 및 목적

게임 개발 중 기획서와 구현은 반복적으로 변경된다. 변경된 규칙의 영향 범위를 놓치거나 기존 테스트 기대결과를 최신화하지 않으면, 회귀 테스트를 수행하더라도 품질 문제를 놓칠 수 있다.

본 프로젝트는 다음 문제를 개선하기 위해 시작했다.

| 기존 QA 업무의 부담 | 적용한 개선 방식 |
| :--- | :--- |
| 기획서 변경사항과 관련 TC를 수동으로 확인 | Git 기반 변경 감지 및 요구사항 추적성 매핑 |
| 테스트 작성·수정 시 누락 또는 잘못된 기대결과 발생 | Generator와 Evaluator의 역할 분리 및 재검수 |
| AI가 생성한 코드를 무조건 신뢰할 위험 | 명시적인 검수 기준, 사용자 승인, SHA-256 변경 검증 |
| 반복적인 테스트 실행과 결과 분류 | Python 실행 모듈과 Playwright, Result Analyzer 연계 |

**설계 목표:** AI가 담당할 분석·검수와 코드가 담당할 결정적 검증을 분리하고, QA 담당자가 승인 및 최종 판단을 통제할 수 있는 구조를 구현하는 것.

## 2. 벤치마킹 및 적용

| 참고한 구조 | 프로젝트 적용 |
| :--- | :--- |
| [Microsoft Playwright Test Agents](https://playwright.dev/docs/test-agents) | Planner, Generator, Healer를 실습하고 테스트 계획과 자동화 코드 작성에 활용 |
| [Anthropic – Building effective agents](https://www.anthropic.com/research/building-effective-agents) | Evaluator-optimizer 패턴을 참고하여 Generator와 독립 Evaluator 간 피드백 루프 구성 |

기존 에이전트를 활용하는 데 그치지 않고, 게임 기획 규칙의 정합성 및 추적성을 검수하는 **Game QA Evaluator**와 실제 테스트 실패를 분류하는 **Game QA Result Analyzer**를 별도로 정의했다.

## 3. 시스템 아키텍처

```mermaid
flowchart TD
    A["게임 기획서 변경"] --> B["Python · Git 변경 감지"]
    B --> C["추적성 기반 직접 영향 TC 선정"]
    C --> D["Codex · AI 영향 분석"]
    D --> E["Playwright Generator"]
    E --> F["Game QA Evaluator"]
    F -->|수정 필요| E
    F -->|APPROVED| G["사용자 검토 및 승인"]
    G --> H["SHA-256 · Git 기준 검증"]
    H -->|변경 감지| D
    H -->|일치| I["Python · Playwright 회귀 테스트"]
    I --> J["JSON 실행 결과"]
    J --> K["Game QA Result Analyzer"]
    K --> L["실패 유형 분류 · 이슈 보고"]

    classDef ai fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef code fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef human fill:#fef3c7,stroke:#d97706,color:#78350f
    class D,E,F,K ai
    class B,C,H,I,J code
    class G human
```

### 주요 구성 요소

| 구성 요소 | 담당 역할 |
| :--- | :--- |
| [Change Detector](qa/change_detector.py) | 규칙 ID 단위 변경 감지 및 직접 영향 TC 매핑 |
| [Traceability](qa/traceability.json) | 요구사항 ID와 TC ID 연결 |
| [Playwright Agent 정의](.codex/agents/) | 테스트 계획 수립, 코드 생성 및 테스트 코드 오류 수정 지원 |
| [Game QA Evaluator](.codex/agents/game_qa_evaluator.toml) | 기획·테스트의 정합성, 예외·경계값 검증, 승인 범위 및 기존 검증 보존 확인 |
| [Game QA Result Analyzer](.codex/agents/game_qa_result_analyzer.toml) | 실행 결과와 소스 근거를 비교하여 실패 원인 분류 및 이슈 도출 |
| [Regression Runner](qa/run_regression.py) | 직접·간접 영향 TC 선정 검증, 실행, 결과 집계 |
| [Orchestrator](qa_agent.py) | 변경 감지 → 사람 승인 기록 → 해시 확인 → 회귀 테스트 실행을 제어 |
| [GitHub Actions](.github/workflows/playwright.yml) | Push·PR·수동 실행 시 변경 감지, 단위 테스트, 전체 회귀 테스트 및 결과 보존 |

**로컬과 CI의 역할을 분리했다.** 로컬에서는 Codex AI 검토 및 사용자 승인과 함께 영향 기반 회귀 테스트를 실행한다. CI에서는 별도 AI API 호출 없이 전체 회귀 테스트를 수행하여 코드 변경에 대한 기본 품질을 검증한다.

## 4. QA 검증 대상 — RPG Sandbox

실제 게임 QA의 요구사항 변경 상황을 재현하기 위해 웹 기반 가상 RPG 던전 **심연의 유적**을 직접 구축했다.

![심연의 유적 던전 입장 및 QA 테스트 설정 화면](docs/images/sandbox.png)

*v1.1의 일일 최대·기본 잔여 횟수 5회와 레벨·골드·잔여 횟수를 변경하거나 초기화하는 QA 설정을 확인할 수 있다.*

- 캐릭터 레벨, 보유 골드, 잔여 입장 횟수에 따른 입장 가능 여부 판단
- 입장 성공 시 골드 및 잔여 횟수 차감
- 입장 실패 시 자원 유지 및 실패 사유 표시
- 복수 조건 미충족 시 실패 사유 우선순위 처리
- 상태 변경 및 초기화를 위한 QA 테스트 설정 제공

검증 대상은 [기획서](requirements/dungeon-entry.md), [테스트 계획서](specs/game/dungeon-entry-test-plan.md), [자동화 테스트 코드](tests/game/dungeon-entry.spec.ts)로 연결된다.

테스트 설계에는 경계값 분석, 결정 테이블, 상태전이 시나리오를 적용했다.

## 5. 검증 사례 — 던전 입장 제한 변경

### 기획 변경 및 영향 분석

| 구분 | v1.0 | v1.1 |
| :--- | :---: | :---: |
| 일일 최대 입장 횟수 | 3회 | 5회 |
| 기본 잔여 횟수 | 3회 | 5회 |
| 입장 비용 | 100 Gold | 100 Gold |
| 직접 변경 규칙 | DNG-R001 | DNG-R001 |

Python 변경 감지 결과, DNG-R001에 직접 연결된 DNG-TC-010을 선정했다. AI 영향 분석에서 공유되는 성공·실패 경로를 고려하여 나머지 9개 TC를 간접 영향으로 분류하고 기존 기대결과를 유지했다.

### 결함 검출 및 수정 후 재검증

| 회귀 테스트 | v1.1 테스트 × v1.0 구현 | v1.1 테스트 × v1.1 구현 |
| :--- | :---: | :---: |
| 기존 입장 조건 TC-001~009 | 9 PASS | 9 PASS |
| 최대 입장 및 초기화 TC-010 | 1 FAIL | 1 PASS |
| 전체 | **9/10 (90%)** | **10/10 (100%)** |

v1.0 구현에 v1.1 테스트를 실행하여 의도적인 버전 불일치를 검출했다. 입장은 3회만 성공하고 4·5회차가 조기 차단되었으며, 이후 골드와 잔여 횟수 관련 Assertion도 연쇄적으로 실패했다.

Result Analyzer는 11개의 Assertion 실패를 서로 다른 결함으로 보고하지 않고, 최대 입장 횟수 상수의 미반영이라는 하나의 근본 원인으로 분류했다.

**DNG-ISSUE-001:** 최대·기본 잔여 입장 횟수가 3회로 유지되어 4·5회차 입장이 차단됨.

게임 구현의 상수를 5로 변경한 후, 동일한 기대결과로 전체 회귀 테스트를 다시 실행하여 10개 모두 통과했다.

> 이 사례는 실제 상용 게임에서 발견한 미공개 결함이 아니라, 설계한 QA 시스템의 결함 검출 능력을 검증하기 위해 의도적으로 구성한 실험이다.

상세 증거: [수정 전후 회귀 테스트](docs/evidence/regression-before-and-after.md) · [Result Analyzer 이슈 분석](docs/evidence/result-analysis.md)

## 6. AI Agent 평가 및 개선 사례

Generator가 만든 테스트를 독립적으로 검수하는 과정에서 AI의 판정 오류와 테스트 품질 문제를 발견했다.

| 발견한 문제 | 개선한 방식 |
| :--- | :--- |
| 기본 서브에이전트가 실행되며 제품 구현 불일치를 테스트 품질 문제로 판단 | 커스텀 에이전트 설정 확인, 검수 범위 및 판정 원칙 명확화 |
| 기본 잔여 횟수의 미확정 사항이 이전 영향 분석에 남음 | 승인된 v1.1 기획에 맞춰 분석 갱신 |
| 초기 상태가 변경되지 않아 초기화 기능이 고장 나도 통과 가능 | 레벨·골드·잔여 횟수 변경 후 초기화 복구 검증 |
| 복수의 실패 사유가 동시에 표시되어도 기대 문구 포함 여부만으로 통과 가능 | 기대 사유 외 다른 두 사유가 표시되지 않는지 추가 검증 |

개선된 Evaluator로 재검수하여 최종적으로 9개 검수 기준을 모두 통과했다.

`FAIL` → `CHANGES_REQUIRED` → `APPROVED`

AI 결과를 그대로 사용하기보다 **업무 기준을 정의하고 판단 오류를 확인한 후 피드백을 통해 검증 품질을 개선**한 과정이다.

[영향 분석 및 AI 검수 개선 증거](docs/evidence/impact-and-evaluation.md)

## 7. 실행 제어 및 안전장치

- **승인 게이트:** Evaluator가 APPROVED가 아닌 경우 승인된 테스트 실행을 허용하지 않는다.
- **사람 승인:** Orchestrator에서 사용자 확인을 명시적으로 기록한다.
- **변경 감지:** 승인 당시 기획서·계획서·테스트 코드·보고서 등 지정 파일의 SHA-256과 Git 기준을 실행 전에 확인한다.
- **결과 정합성:** 선정 TC와 실제 결과의 일치 여부, 실행 누락·중복, Skip 및 Flaky 등을 검증한다.
- **결과 보존:** 실행 ID별 디렉터리를 사용하여 이전 실행 기록의 덮어쓰기를 방지한다.

[실행 모듈 및 Orchestrator 검증 증거](docs/evidence/runner-and-orchestrator.md)

## 8. GitHub Actions CI

Push, Pull Request 및 수동 실행을 지원한다.

```mermaid
flowchart LR
    A["Push / PR"] --> B["단위 테스트"]
    B --> C["기획 변경 감지"]
    C --> D["Sandbox 서버 구동"]
    D --> E["Chromium 전체 회귀 테스트"]
    E --> F["CI 판정 및 Artifact 보존"]
```

[최초 Push CI 상세 실행](https://github.com/Dalleyung/Game-QA-Agent/actions/runs/51735893877)은 **Success**로 완료됐다.

- **전체 CI 소요 시간** 45초
- **Chromium 회귀 테스트 소요 시간** 5.11초
- **Chromium 실행 결과** 10 PASS / 0 FAIL / 0 SKIP / 0 Flaky

실행 결과는 GitHub Actions의 Summary 및 Artifact에서 확인할 수 있다.

![GitHub Actions의 Game QA CI 성공 요약과 결과 Artifact](docs/images/ci-success.png)

*Python 단위 테스트 성공, Chromium 회귀 테스트 10건 통과, 결과 Artifact 생성을 확인할 수 있다.*

[워크플로우 실행 이력](https://github.com/Dalleyung/Game-QA-Agent/actions/workflows/playwright.yml)

## 9. 실행 방법

### 9-1. 환경 설치

권장 환경: Git, Node.js 24, Python 3.12. AI 검토 단계까지 재현하려면 Codex CLI도 필요하다.

```powershell
git clone https://github.com/Dalleyung/Game-QA-Agent.git
cd Game-QA-Agent
npm ci
npx playwright install chromium
```

Windows PowerShell에서 실행 정책으로 `npm` 또는 `npx` 호출이 차단되면 설치 명령을 다음과 같이 실행한다.

```powershell
npm.cmd ci
npx.cmd playwright install chromium
```

macOS와 Linux에서는 터미널에서 위 기본 설치 명령의 `npm`과 `npx`를 사용한다. Python 명령이 `python3`로 설치된 환경에서는 아래 예시의 `python`을 `python3`로 바꿔 실행한다. Linux에서 Chromium의 시스템 의존성 설치가 필요한 경우 `npx playwright install --with-deps chromium`을 사용한다.

운영체제별 기본 검증 범위는 다음과 같다.

| 환경 | 실행 범위와 확인된 검증 |
| :--- | :--- |
| Windows | 로컬 Python 단위 테스트와 Chromium 회귀 실행 기록이 있다. PowerShell에서 npm 명령이 차단될 때 사용할 명령은 위에 안내한다. |
| Linux | Ubuntu GitHub Actions에서 Python 단위 테스트와 Chromium 전체 회귀를 실행했다. |
| macOS | Python 표준 라이브러리, Git, Node.js 및 로컬 Playwright를 사용하는 기본 검증과 Python Orchestrator는 실행 가능한 구조다. macOS 실제 실행은 미검증이다. |

Python Orchestrator는 Git과 로컬 Playwright를 직접 호출한다. 승인에 필요한 검수 보고서를 갖춘 상태에서 macOS와 Linux에서도 실행할 수 있는 구조이며, 두 환경에서 AI 검수부터 승인·영향 기반 실행까지 이어지는 전체 로컬 흐름은 미검증이다.

### 9-2. AI 없이 기본 검증 실행

```powershell
python -B -m unittest discover -s qa -v
```

별도 터미널에서 Sandbox 서버를 실행한다.

```powershell
python -m http.server 4173 --bind 127.0.0.1 --directory sandbox
```

브라우저에서 [http://127.0.0.1:4173/](http://127.0.0.1:4173/)에 접속하거나, 프로젝트 루트의 다른 터미널에서 전체 던전 회귀 테스트를 실행한다.

```powershell
npx playwright test tests/game/dungeon-entry.spec.ts --project=chromium --workers=1 --retries=0
```

Windows PowerShell에서 `npx` 호출이 차단되면 다음 명령으로 같은 테스트를 실행한다.

```powershell
npx.cmd playwright test tests/game/dungeon-entry.spec.ts --project=chromium --workers=1 --retries=0
```

현재 v1.1 게임 구현 기준으로 자동화 TC 10개를 실행할 수 있다.

### 9-3. 영향 기반 AI QA 워크플로우 실행

Planner, Generator, Healer의 [현재 MCP 설정](.codex/agents/)은 Windows에서 `cmd /c npx playwright run-test-mcp-server`를 호출한다. macOS와 Linux에서 이 세 Agent를 사용하려면 각 MCP 실행 명령과 인자를 해당 환경에 맞게 별도로 설정해야 한다. macOS와 Linux에서 변경한 MCP 설정은 미검증이다.

**1. 변경 감지**

```powershell
python qa_agent.py detect --base qa-v1.0
```

v1.0 기준 Tag와 현재 기획서를 비교하며, `artifacts/impact-report.json`과 `artifacts/change-context.json`을 생성한다.

**2. AI 영향 분석 및 검수 (Codex에서 실행)**

프로젝트 루트에서 Codex를 실행한다. 현재 기획서, 변경 감지 보고서, 추적성, 테스트 계획서 및 코드를 바탕으로 영향 분석을 수행하여 `artifacts/ai-impact-analysis.json`을 생성한다.

- `changed_rules`: 변경 감지 보고서의 규칙 ID, 변경 유형 및 전후 값과 일치
- `direct_tests`: 추적성에서 선정한 직접 영향 TC ID와 일치
- `indirect_tests`: 간접 영향 TC ID 및 선정 근거

변경된 테스트가 필요한 경우 Generator에게 승인 범위 내 수정 작업을 요청한다. 이후 `game_qa_evaluator` 커스텀 서브에이전트로 독립 검수를 수행하고 `artifacts/evaluation-report.json`을 생성한다. 실제 검수 결과가 APPROVED인 경우에만 다음 단계로 진행한다.

> 공개 저장소의 `docs/evidence/`는 이전 검증 사례의 증거다. 새로운 실행에 필요한 AI 보고서 및 승인 기록은 현재 소스를 기준으로 생성해야 한다.

**3. 사용자 승인 및 실행**

```powershell
python qa_agent.py approve --confirm
python qa_agent.py run --scope direct --run-id demo-direct
python qa_agent.py run --scope regression --run-id demo-regression
```

- `direct`: 직접 영향 TC만 실행
- `regression`: 직접·간접 영향 TC 실행
- 실행 ID는 기존 디렉터리와 중복되지 않는 고유한 값을 사용한다.

승인 이후 승인 대상 파일이나 Git 기준이 변경되면 재검수 및 재승인이 필요하다.

**4. 결과 분석**

실행이 완료되면 `artifacts/runs/<run-id>/playwright.json`, `run-summary.json`, 테스트 결과 디렉터리가 생성된다. Codex의 `game_qa_result_analyzer`에 해당 보고서와 기획서·테스트 코드·구현을 제공해 실패 유형, 근본 원인, 증거, 후속 조치를 분석할 수 있다.

실패 유형은 PRODUCT_MISMATCH, TEST_CODE_ERROR, ENVIRONMENT_ERROR, INCONCLUSIVE로 구분하며, 제품 불일치를 숨기기 위한 자동 테스트 수정은 수행하지 않는다.

## 10. 프로젝트 구조

```text
Game-QA-Agent/
├── .codex/agents/          # Playwright 및 커스텀 AI Agent 정의
├── .github/workflows/      # Game QA CI
├── requirements/           # 게임 기획서
├── sandbox/                # RPG Sandbox 구현
├── specs/game/             # 테스트 계획
├── tests/game/             # Playwright 자동화 테스트
├── qa/
│   ├── change_detector.py  # 기획서 변경 감지
│   ├── traceability.json   # 요구사항–TC 매핑
│   ├── run_regression.py   # 회귀 테스트 실행 및 집계
│   └── test_*.py           # Python 단위 테스트
├── docs/evidence/          # 공개용 검증 증거와 이슈 분석
├── qa_agent.py             # 워크플로우 제어
└── README.md
```

## 11. 구현 범위 및 향후 개선

- Codex 기반 AI 단계는 사용자가 실행하고 승인하는 형태다. 별도 AI API를 호출하는 무인 자율 Agent나 AI 검수까지 자동 수행하는 CI는 아니다.
- 테스트 대상은 웹 기반 RPG Sandbox이며 Unity·Unreal 실게임 클라이언트, 실제 일일 초기화 및 서버 저장은 검증 범위에 포함하지 않았다.
- 변경 감지는 안정적인 규칙 ID에 의존한다. 자유 형식 기획 변경 및 미확정 정책은 추가 검토가 필요하다.
- SHA-256 검증은 승인 대상 파일의 변경을 확인하는 장치이며 파일 잠금, 사용자 인증, AI 판단의 정확성 보증 기능은 아니다.
- 실제 프로젝트 확장 시 게임 엔진 자동화, API·서버 상태 검증, Jira 이슈 관리 연동, 반복 실행 및 브라우저 확장, 승인 절차의 개선을 고려할 수 있다.

## 프로젝트를 통해 확보한 경험

요구사항 추적성을 기반으로 회귀 테스트를 설계하고, AI의 생성 결과를 검수·개선하며, 테스트 실행과 결함 분석에 이르기까지 QA 프로세스를 하나의 워크플로우로 구축했다. 개발 과정에서 정상 실행뿐 아니라 누락된 테스트, 잘못된 승인, 실행 중복과 같이 자동화 시스템 자체에서 발생할 수 있는 품질 위험도 검증했다.
