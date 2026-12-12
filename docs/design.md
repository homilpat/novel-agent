# Novel MCP 상세 설계 (해커톤판)

전체 구성과 범위는 `docs/architecture.md`, 임의로 정한 값은 `docs/development/open-decisions.md`에 있다.
이 문서는 코드를 쓰기 전에 정해야 하는 입력, 출력, 처리 규칙을 정한다.

---

## 1. 공통 규칙

### 1.1 이름으로 가리키기
- 호스트 LLM은 인물과 소품을 **이름이나 별칭**으로 가리킨다. 서버가 id로 바꾼다.
- 변환 순서: 정확히 같은 `Character.name` → 정확히 같은 `Alias.name` → 이번 commit의 `new_entities` → 없으면 그 항목 거부
- id는 서버가 만든다: 인물 `c1, c2, ...`, 소품 `i1, i2, ...`, 사건 `e{화}_{순번}`. LLM이 id를 지어내지 않게 한다.

### 1.2 도구 반환 형식
```
성공: {"summary": "<작가에게 보여 줄 문장>", "data": {<LLM용 구조화 값>}}
실패: {"summary": "<무엇이 왜 안 됐는지 문장>", "data": {"rejected": [...]}}
```
- `summary`에는 id, 영어 코드값, 필드명, 괄호 기호(`{}[]`)를 넣지 않는다. presenter만 만든다.
- 예외가 나도 스택트레이스 대신 "기록 중 문제가 생겨 이번 화는 저장하지 않았어요" 같은 문장을 돌려준다.

### 1.3 작품 범위
모든 도구는 `work_id`를 받는다. 모든 노드에 `work_id`가 있고 질의는 항상 `work_id`로 거른다.

---

## 2. 도구 입출력

### 2.1 `work`
| action | 입력 | data |
|---|---|---|
| create | title, genre, target_eps, logline(선택) | work_id |
| get | work_id | 제목, 장르, 목표 화, 마지막 기록 화, 인물 목록(이름, 등급) |

`work_id`는 `w` + 6자리 무작위 문자.

### 2.2 `character`
| action | 입력 | data |
|---|---|---|
| upsert | work_id, name, aliases[], tier(main/support/extra), personality{core, inner, situational[{when, behavior}], speech, charm_points[]}, arc{lie, truth, direction}, backstory[{when, event, shaped}], origin(author/ai) | id |
| get | work_id, name | 인물 전체 + 별칭 |

- upsert는 이름으로 찾아서 있으면 고치고 없으면 만든다. 넘어온 필드만 바꾼다.
- personality, arc, backstory는 구조를 강제하지 않고 JSON 문자열로 노드 속성에 저장한다(Neo4j는 중첩 객체를 속성으로 못 담음).

### 2.3 `context_for`
| 입력 | 출력 |
|---|---|
| work_id, ep(쓸 화), characters[](등장 예정 인물 이름, 선택) | `text`: 집필용 맥락 한 덩어리(아래 순서) |

1. 진행: "이번은 12화, 목표 100화"
2. 직전 3화 요약
3. 인물별: 등급, core, inner, situational, 말투, 아크 방향, 최근 facet 3개 (ep 이전 것만)
4. 그 인물들 사이 관계 (ep 시점)
5. 그 인물들의 소지품 (ep 시점)

`characters`를 안 주면 직전 화 등장인물을 쓴다. 6,000자를 넘으면 2를 2화로, 그다음 단역을 뺀다.
이 도구는 LLM만 읽으므로 summary는 "12화 집필 맥락을 준비했어요" 한 줄.

### 2.4 `commit_episode`
| 입력 | 설명 |
|---|---|
| work_id | |
| ep | 화 번호 |
| text | 본문 전체 (누락 알림 계산용) |
| extraction | 아래 3장 형식 |

data: 새 인물, 승격, 관계 변화, 소품 이동, facet, 누락 알림, 거부 항목 (id 포함)

### 2.5 `state`
| kind | 입력 | data |
|---|---|---|
| character | work_id, name, ep | 성격, 아크, 그 화까지의 facet 시간순(화, 종류, 내용, 계기 사건 요약) |
| relations | work_id, ep | 그 화 시점 관계 목록(누가, 누구에게, 상태, 언제부터) |
| items | work_id, ep | 그 화 시점 소품별 소유자 |

### 2.6 `report` (시간 남으면)
| kind | data |
|---|---|
| ai_usage | 화별 본문 작성자(human/ai/mixed), 인물 설정 출처(작가/AI) 집계 |

---

## 3. 추출 JSON (commit 입력)

```json
{
  "summary": "지안이 타이머 사진을 단톡방에 올린다",
  "author": "ai",
  "characters_present": ["도윤", "지안", "박 선장"],
  "new_entities": [
    {"type": "Character", "name": "박 선장", "note": "선착장 노인"},
    {"type": "Item", "name": "방수 칩", "owner": "도윤"}
  ],
  "events": [
    {"key": "a", "summary": "지안이 사진 공개", "participants": ["지안"], "causes": []},
    {"key": "b", "summary": "도윤이 칩을 강모에게 넘김", "participants": ["도윤", "강모"], "causes": ["a"]}
  ],
  "changes": [
    {"kind": "relation", "subject": "도윤", "object": "지안", "value": "동료", "trigger": "a"},
    {"kind": "item_move", "item": "방수 칩", "from": "도윤", "to": "강모", "trigger": "b"}
  ],
  "facets": [
    {"char": "해숙", "text": "불안하면 더 친절해짐", "type": "reveal"},
    {"char": "도윤", "text": "원인보다 사람을 먼저 챙기기 시작함", "type": "change", "trigger": "b"}
  ]
}
```

| 필드 | 필수 | 규칙 |
|---|---|---|
| summary | 예 | 한두 문장 |
| author | 예 | ai, human, mixed |
| characters_present | 예 | 이름 또는 별칭 |
| new_entities | 아니오 | Character(name, note), Item(name, owner 선택) |
| events[].key | 예 | 이번 commit 안에서만 쓰는 짧은 이름. 서버가 `e{화}_{순번}`으로 바꿈 |
| events[].causes | 아니오 | 같은 commit의 key, 또는 이전 화 사건 id |
| changes.relation | | subject, object, value(관계 상태 한 마디). 방향 있음 |
| changes.item_move | | item, to 필수. from은 현재 소유자 확인용(생략하면 검사 안 함) |
| changes[].trigger | 아니오 | 이번 commit의 event key |
| facets[].type | 예 | reveal 또는 change. **change는 trigger 필수** |

---

## 4. commit 처리 규칙

한 트랜잭션 안에서 순서대로 처리한다. 항목 단위 거부는 나머지 저장을 막지 않는다.

| 단계 | 규칙 | 결과 |
|---|---|---|
| 0. 화 번호 | 이미 기록된 화면 아무것도 바꾸지 않고 "이미 기록된 화" 반환(재전송 대비). 마지막 화+1보다 크면 전체 거부 | |
| 1. 형식 | pydantic 검증 실패 → 전체 거부, 어느 항목이 왜 틀렸는지 문장으로 | |
| 2. 새 항목 | new_entities 이름이 기존 이름, 별칭과 같으면 **새로 만들지 않고 기존 것으로 처리**하고 알림 | 새 인물은 등급 extra |
| 3. 이름 변환 | 1.1 순서. 못 찾은 이름이 들어 있는 사건, 변경, facet만 거부 | |
| 4. 소품 이동 검사 | from이 있고 현재 소유자와 다르면 거부 | |
| 5. 쓰기 | Episode, APPEARS_IN, Event, Change, 상태 엣지, Facet | |
| 6. 승격 | 이번 화 등장 extra 중 등장 화 2개 이상 또는 main과 열린 관계가 있으면 support | |
| 7. 누락 알림 | 작품의 모든 인물 이름과 별칭(2글자 이상)이 본문에 있는데 characters_present에 없음 | 알림만 |

### 4.1 상태 엣지 쓰기 (Cypher 요지)

```cypher
// 관계 변경: 기존 열린 엣지 닫고 새로 연다
MATCH (a:Character {work_id:$w, id:$s}), (b:Character {work_id:$w, id:$o})
OPTIONAL MATCH (a)-[old:RELATES]->(b) WHERE old.to_ep IS NULL
SET old.to_ep = $ep
CREATE (a)-[:RELATES {state:$value, from_ep:$ep, to_ep:null, via_change:$cid}]->(b)

// 소품 이동: 소품 기준으로 열린 OWNS를 닫는다
MATCH (i:Item {work_id:$w, id:$item}), (to:Character {work_id:$w, id:$to})
OPTIONAL MATCH (:Character)-[old:OWNS]->(i) WHERE old.to_ep IS NULL
SET old.to_ep = $ep
CREATE (to)-[:OWNS {from_ep:$ep, to_ep:null, via_change:$cid}]->(i)
```

### 4.2 시점 조회 조건
`r.from_ep <= $ep AND (r.to_ep IS NULL OR r.to_ep > $ep)`

### 4.3 Change 노드
`{work_id, id, kind, value, ep, idempotency_key: "<work_id>:<ep>:<순번>"}`, `MERGE`로 생성.
SUBJECT, OBJECT, FROM, TO, IN_EPISODE, TRIGGERS로 연결한다.

---

## 5. 작가에게 보이는 요약 (presenter)

```
12화를 기록했어요.
- 새 인물: 박 선장 (단역)
- 조연으로 올라간 인물: 박 선장 (두 번째 등장)
- 관계 변화: 도윤 → 지안 "동료"
- 소품 이동: 방수 칩 (도윤 → 강모)
- 드러난 면: 해숙 "불안하면 더 친절해짐"
- 달라진 면: 도윤 "원인보다 사람을 먼저 챙기기 시작함"
확인해 주세요: 본문에 "강모"가 나오는데 이번 화 등장인물에 없어요.
저장하지 못한 것: "칠성"이라는 인물을 찾지 못해서 그 인물이 나오는 관계 변화 1건은 빼고 기록했어요.
```

- 빈 항목은 줄째 뺀다. 등급은 주연, 조연, 단역으로 바꿔 쓴다.
- 오류 문장 예
  - 화 번호 건너뜀: "아직 11화가 기록되지 않아서 12화를 기록할 수 없어요."
  - 형식 오류: "사건 2번에 요약이 없어서 이번 화를 저장하지 않았어요."
  - DB 연결 실패: "기록 저장소에 연결하지 못했어요. 잠시 후 다시 시도해 주세요."

---

## 6. 모듈 경계

| 모듈 | 하는 일 | 하지 않는 일 |
|---|---|---|
| `server.py` | 도구 등록, 입력을 schema로 검증, graph 호출, presenter 호출 | Cypher, 문장 만들기 |
| `schema.py` | pydantic 모델 (Work, CharacterIn, Extraction 등) | DB 접근 |
| `graph.py` | 모든 Cypher. commit은 함수 하나가 트랜잭션 하나 | 문장 만들기 |
| `presenter.py` | graph 결과(dict) → 한국어 문장 | DB 접근 |

graph 함수는 결과를 dict로 돌려준다. 예: `commit_episode(...) -> {"new_characters": [...], "promoted": [...], "relations": [...], "item_moves": [...], "facets": [...], "missing": [...], "rejected": [...]}`

---

## 6-1. 상태는 기록을 다시 적용해서 만든다

모든 상태 엣지는 Change를 적용한 결과다. commit은 새 Change를 하나씩 적용하고, revise는 상태 엣지를 모두 지운 뒤 적용된 Change를 화, 순번 순으로 다시 적용한다. 둘 다 같은 `apply_change` 함수를 쓴다.

| Change 종류 | 상태 엣지 | 방향 | 새로 열기 전에 닫는 범위 | 단계 |
|---|---|---|---|---|
| relation | RELATES {state} | 인물 → 인물 | 같은 두 인물 사이 | 1 |
| item_move | OWNS | 새 소유자 → 소품 | 그 소품의 모든 소유 | 1 |
| move | LOCATED | 인물 → 장소 | 그 인물의 모든 위치 | 1 |
| status | STATUS {state: active, exited, dead} | 인물 → 그 화 | 그 인물의 모든 상태 | 1 |
| role | ROLE {state: main, support, extra} | 인물 → 자기 자신 | 그 인물의 모든 역할 | 1 (등록, 자동 승격, AI 추출, 작가 수정이 모두 남김) |
| speech | SPEAKS_TO {level, title} | 인물 → 인물 | 같은 두 인물 사이 | 2 |
| knowledge | KNOWS {mode: knows, hides, believes} | 인물 → 사실 | 같은 인물과 사실 사이 | 3 |
| item_value | (엣지 없음, 소품 값 갱신) | | | 3 |

Change는 대상 id를 속성(`subject_id`, `object_id`, `from_id`)으로도 가진다. 재적용은 속성만 읽는다. SUBJECT, OBJECT 엣지는 그래프로 보여 주기 위한 것이다.

## 6-2. 1단계에서 추출 JSON에 더하는 것

```json
{
  "picked_by": "author",
  "new_entities": [{"type": "Location", "name": "선착장"}],
  "changes": [
    {"kind": "move", "subject": "도윤", "to": "선착장", "trigger": "a"},
    {"kind": "status", "subject": "박 선장", "value": "dead", "trigger": "b"}
  ]
}
```

- `picked_by`: 이번 화 전개를 고른 사람(author, ai). 선택지 기록 도구 대신 쓴다
- 새 소품의 `owner`는 내부적으로 item_move Change(이전 소유자 없음)로 기록한다. 그래야 재적용으로 다시 만들 수 있다
- status 값: active(복귀 포함), exited, dead

## 6-2-1. 성격: 핵심 + 현재 인물상 + 그 뒤에 생긴 면

성격의 면을 "유효/무효"로 나누지 않는다. 변화는 점진적이고 되돌아가기도 하며, 모순된 면이 함께 있는 것이 입체감이다.

| 층 | 저장 | 맥락에 넣는 것 |
|---|---|---|
| 핵심 | Character.personality.core (작가, 잠금 가능) | 항상 |
| 현재 인물상 | Portrait 노드 {ep, text}. 화 기록의 `portraits`로 추가. 옛 것도 지우지 않음 | 그 화 시점의 가장 최근 것 |
| 그 뒤에 생긴 면 | Facet 노드 | 현재 인물상 이후의 면 전부 |

인물상 이후 면이 5개 이상 쌓이면 commit 결과에 "인물상을 다시 정리해 주세요"를 넣는다. 서버는 어떤 면이 유효한지 판정하지 않는다.

## 6-3. 기록 강제
`context_for`(3단계부터 `plan_next`도)는 ep가 1이 아니고 ep-1화가 기록되지 않았으면 맥락 대신 "아직 N화가 기록되지 않았어요. 먼저 기록해 주세요."를 돌려준다.

## 6-4. 도구 호출 기록
모든 도구 호출마다 `ToolCall {work_id, ts, tool, summary}`를 남긴다. summary는 presenter가 만든 문장의 첫 줄이다.

## 7. 테스트 목록

| 파일 | 경우 |
|---|---|
| `test_commit.py` | 새 단역 자동 등록 / 두 번째 화 등장 시 조연 승격 / 관계 바뀌면 이전 엣지 닫힘, 1화 시점 조회는 옛 관계 / 소유자가 아닌 인물에게서 소품 이동 거부 / 같은 화 재전송 시 중복 없음 / 화 번호 건너뛰면 거부 / 못 찾은 이름은 해당 항목만 거부 / change facet에 trigger 없으면 형식 오류 / 본문에 있는데 등장인물에 없는 이름 알림 |
| `test_presenter.py` | 모든 요약 문장에 `c\d+`, `i\d+`, `e\d+_\d+`, `w[a-z0-9]{6}` 패턴, 대문자 코드, `{}[]`가 없음 |
| `test_no_abs_paths.py` | 저장소 파일에 드라이브 문자 경로, 홈 폴더 경로, 사용자 이름이 없음 |

`test_commit.py`는 테스트 전용 `work_id`를 쓰고 끝나면 지운다. Neo4j에 못 붙으면 건너뛴다.
