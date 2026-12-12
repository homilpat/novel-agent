# Novel MCP 아키텍처 (해커톤 24시간판)

전체 요구사항은 `novel-mcp-spec.md`에 있다. 이 문서는 마감(한국 시간 12월 14일 01:00)까지 만들 범위만 다룬다.

## 1. 구성

```mermaid
flowchart LR
  A[작가] <--> H[Claude 등 MCP 호스트<br/>공동 작가: 집필, 추출 JSON 작성]
  H <-->|MCP 도구 호출| S[Novel MCP 서버<br/>Python + FastMCP<br/>기록관]
  S <-->|Cypher| N[(Neo4j<br/>지식그래프)]
  N -.->|시각화| B[Neo4j Browser]
```

### 1-1. 공동작가 에이전트 (같은 엔진 위)

```mermaid
flowchart LR
  A[작가] <-->|웹 화면 Figma Make| W[web.py 웹 API]
  W --> G[agent.py 공동작가 에이전트]
  G <-->|계획, 집필, 추출| C[Claude API]
  G <-->|MCP 도구 호출 stdio| S[Novel MCP 서버]
  W -->|화면용 읽기, 승인 기록| E[graph.py 엔진]
  S --> E --> N[(Neo4j)]
```

- MCP 서버는 도구 묶음, 에이전트는 그 도구를 쓰는 작가 비서다. 에이전트도 기록과 조회는 MCP 도구로만 한다.
- 한 화의 순서(맥락 → 선택지 → 작가 선택 → 집필 → 추출 → 기록)는 코드가 지키고, 계획, 집필, 추출만 Claude가 한다.
- 추출은 구조화 출력으로 스키마를 강제한다. 결과 중 AI가 만든 인물, 인물상은 작가 승인 목록으로 보낸다.

- 서버는 글을 쓰거나 판단하지 않는다. 집필과 추출은 호스트 LLM(또는 공동작가 에이전트)이 하고, 서버는 저장, 검증, 조회만 한다.
- 실행 위치: 코드는 공유 폴더에 있고, 실행(python, 테스트, Neo4j)은 모두 공유 폴더를 가진 서버 PC에서 한다. 작업 PC는 SSH로 명령만 보낸다.
- Neo4j: Docker 없이 Neo4j 5.26 Community + Java 21을 서버 PC 사용자 폴더에 설치. 접속은 서버 PC 안에서만(localhost:7687)
- MCP 연결
  - 개발: Claude가 SSH로 서버 PC의 MCP 서버를 표준 입출력(stdio)으로 실행
  - 데모 URL: HTTP로 연결. DB 주소는 환경변수 `NEO4J_URI`로만 바꾼다(코드 수정 없음)
- Neo4j Browser는 SSH 터널(7474, 7687)로 작업 PC 브라우저에서 연다

## 2. 폴더 구조

```
novel_mcp/
  server.py       도구 정의. 입력을 받아 graph/presenter를 호출만 한다
  schema.py       pydantic 모델: 추출 JSON, 인물, 작품
  graph.py        Neo4j 쓰기와 읽기 (Cypher 전부 여기)
  presenter.py    사람에게 보여 줄 요약 문장 생성 (내부 ID, 코드값 노출 금지)
                  (제약 조건, 인덱스는 graph.init_schema에 있음)
  agent.py        공동작가 에이전트: Claude API로 계획, 집필, 추출. 기록은 MCP 도구로
  web.py          화면용 웹 API (Starlette). 실행: uv run novel-agent
scripts/
  smoke.py        MCP 프로토콜로 서버를 띄워 1~3화를 기록해 보는 시연 스크립트
tests/
  test_commit.py         commit 처리, 승격, 누락 알림 (Neo4j 필요, 없으면 건너뜀)
  test_presenter.py      요약 문장에 ID, 대문자 코드, {}[] 가 섞이지 않았는지
  test_no_abs_paths.py   저장소 파일에 절대 경로, 사용자 이름이 없는지
  test_web.py            웹 API → 에이전트 → MCP → 그래프 전체 흐름 (가짜 Claude, 비용 없음)
pyproject.toml
README.md
```

## 3. 도구

**문제 21개를 모두 다루도록 범위를 넓혔다. 도구 10개 전체와 만드는 순서는 `docs/coverage.md`가 기준이다.** 아래 표는 1단계에서 만드는 도구다.

| 도구 | action | 하는 일 |
|---|---|---|
| `work` | create, get | 작품 생성(장르, 목표 화 수), 조회 |
| `character` | upsert, get | 인물 등록, 수정. 별칭 함께 저장 |
| `context_for` | | 다음 화 집필용 맥락 묶음 |
| `commit_episode` | | 본문 + 추출 JSON을 받아 그래프에 기록, 결과 요약 반환 |
| `state` | character, relations, items | N화 시점 조회. character는 성격 + 그 시점까지의 facet(성장 서사) |
| `report` (여유) | ai_usage | 장면을 누가 썼는지, 설정을 누가 만들었는지 정리 |

명세에서 여전히 빼는 것: `choose`(선택 기록은 commit에 포함), `publish`, `query`(state가 대신함)

### 도구 반환 형식
```
{
  "summary": "사람이 읽는 요약 (presenter가 생성, ID 없음)",
  "data":    { 호스트 LLM이 다음 호출에 쓰는 구조화 값 (ID 포함) }
}
```
`data`는 LLM용 내부값이다. 작가에게 보여 줄 것은 `summary`뿐이라고 도구 설명에 적는다.

## 4. 데이터 모델 (축소판)

노드: `Work`, `Episode`, `Character`, `Alias`, `Facet`, `Item`, `Event`, `Change`

모든 노드에 `work_id`가 있고 `(work_id, id)`가 유일하다.

| 관계 | 방향 | 속성 |
|---|---|---|
| HAS_EPISODE | Work → Episode | |
| ALSO_KNOWN_AS | Character → Alias | |
| APPEARS_IN | Character → Episode | |
| PARTICIPATES | Character → Event | |
| IN_EPISODE | Event, Change → Episode | |
| CAUSES | Event → Event | |
| TRIGGERS | Event → Change | |
| SUBJECT / OBJECT / FROM / TO | Change → 대상 | |
| HAS_FACET | Character → Facet | type(reveal, change), ep |
| CAUSED_BY | Facet → Event | change 종류만 |
| **RELATES** | Character → Character | state, from_ep, to_ep, via_change |
| **OWNS** | Character → Item | from_ep, to_ep, via_change |

- `Change`가 원본 기록이다. `RELATES`, `OWNS`는 같은 트랜잭션에서 만드는 상태 엣지다.
- 상태 갱신: 기존에 열려 있는 엣지에 `to_ep = 이번 화`를 넣고, 새 엣지를 `from_ep = 이번 화`로 연다.
- N화 시점 조회 조건: `from_ep <= N AND (to_ep IS NULL OR to_ep > N)`
- 멱등성: `Change.idempotency_key = work_id:ep:revision:순번`, `MERGE`로 생성한다. 같은 commit을 다시 보내도 중복되지 않는다.

## 5. commit_episode 처리 순서 (한 트랜잭션)

| 단계 | 내용 | 실패 시 |
|---|---|---|
| 1 | pydantic 검증 | 전체 거부, 어느 필드가 왜 틀렸는지 문장으로 반환 |
| 2 | 이름, 별칭 → id 변환. `new_entities`를 단역으로 등록. 기존 이름과 겹치면 중복 후보로 표시 | 중복 후보 반환 |
| 3 | 무결성 검사: 없는 id 참조, 소품을 갖지 않은 인물에게서 이동 | 해당 항목만 거부 |
| 4 | Episode, Event, Change, 상태 엣지, Facet 기록 | |
| 5 | 자동 승격: 단역이 2개 화 이상에 등장했거나 주연과 관계가 생기면 조연으로 올림 | |
| 6 | 기록 누락 알림: 본문에 등록 인물의 이름이나 별칭이 나오는데 `characters_present`에 없음 | 알림만 |
| 7 | 반환: 이번 화에서 생긴 것, 승격, 누락 알림, 거부 항목 | |

## 6. context_for 구성

명세 8장 중 아래만 넣는다. 크기는 글자 수로 제한한다(10장 참고).

1. 진행 정보: 현재 화, 목표 화
2. 직전 3화 요약
3. 이번 화 등장 예정 인물의 그 시점 상태(성격, 말투, 아크, 최근 facet 3개)
4. 그 인물들 사이의 현재 관계
5. 그 인물들이 가진 소품

넘치면 2를 2화로 줄이고, 그다음 단역을 뺀다.

## 7. 데모 시나리오 (영상 3분 목표)

1. Claude에서 작품을 만들고 주인공 2명 등록
2. 1화 집필 → commit → 새 단역이 자동 등록됨
3. 2화에서 그 단역이 다시 나오고 조연으로 승격됨
4. 3화에서 숨은 면 드러남(reveal), 사건 때문에 달라짐(change) → `state(character)`로 성장 서사 출력
5. 본문에는 나오지만 기록에서 빠진 인물 → 누락 알림
6. Neo4j Browser에서 1화 시점과 3화 시점 관계도 비교

## 8. 시간표

> 이 표는 범위를 넓히기 전의 것이다. 현재 기준은 `docs/coverage.md`의 "만드는 순서"다.

| 한국 시간 (13일) | 할 일 |
|---|---|
| 01:00~03:00 | 기본 틀: pyproject, schema.cypher, 빈 도구 5개 |
| 03:00~11:00 | graph.py: work, character, commit_episode, state |
| 11:00~13:00 | context_for, presenter, 테스트 |
| 13:00~17:00 | Claude에 연결해 데모 시나리오 1~6 실제로 돌려 보기, 버그 수정 |
| 17:00~20:00 | 데모 URL 준비(10장 결정 필요), 여유 시 report(ai_usage) |
| 20:00~23:00 | README, 구조 설명, 영상 녹화, 커버 이미지 |
| **23:00** | **제출 완료** (마감 01:00까지 2시간 여유) |

## 9. 테스트

- `test_commit.py`: 단역 자동 등록, 승격, 누락 알림, 소품 이동 거부, 같은 commit 재전송 시 중복 없음
- `test_presenter.py`: summary에 내부 ID 패턴, 대문자 코드, `{}[]`가 없는지
- `test_no_abs_paths.py`: 저장소 안 파일에 드라이브 경로나 홈 폴더 경로가 없는지

## 10. 정하지 않은 것

`docs/development/open-decisions.md`에 기록한다.
