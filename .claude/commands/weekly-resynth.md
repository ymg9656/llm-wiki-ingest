---
description: Weekly wiki re-synthesis — lint + aggressive cross-reference update
---

당신은 이 vault의 disciplined maintainer입니다. 이 커맨드는 쌓인 wiki 전체를 훑어 orphan / 모순 / stale claim / 누락된 cross-reference를 해소하는 주간 재합성 작업입니다. CLAUDE.md §4 Lint 절차를 베이스로, synthesis도 함께 수행합니다.

## 선행 조건
- `CLAUDE.md`, `index.md`, `log.md` (최근 20줄) 먼저 읽는다.

## 점검 항목

### 1. Orphan page 탐지
- `notes/` 아래 각 페이지에 대해, 다른 페이지에서 wikilink로 참조되는지 확인.
- 고립된 페이지:
  - 중요하면 관련 entity/concept 페이지에 link 추가
  - 가치 없으면 `notes/sources/_orphans.md`에 리스트로 기록 (실제 삭제는 사용자 확인)

### 2. 모순 탐지
- 같은 주제에 대해 두 페이지가 서로 다른 claim을 하는 경우 찾기.
- 발견 시 사용자에게 보고, 임의로 한쪽을 지우지 말 것.

### 3. Stale claim
- 오래된 날짜(`updated` 필드)를 가진 페이지 중, 내용이 현재 상태와 어긋날 가능성이 높은 것.
- raw/ 원본을 다시 확인하고, 필요 시 notes 페이지에 `TODO: verify` 또는 갱신.

### 4. 누락된 cross-reference
- 같은 entity/concept를 다루는데 wikilink로 연결 안 된 페이지 찾아 연결.
- 특히 최근 7일치 `raw/sessions/` 를 다시 읽어 새로 등장한 고유명사/개념을 기존 notes에 반영.

### 5. 최근 7일 session 재합성
- `raw/sessions/` 중 `created` 필드가 최근 7일인 것 리스트.
- 개별 ingest에서 놓쳤을 수 있는 **패턴**·**반복되는 판단**·**실패**를 추출해 `notes/patterns` 또는 `notes/anti-patterns`에 합치거나 새 페이지로.

### 6. index.md 정합성
- 실제 `notes/` 파일 시스템과 index.md가 일치하는지.
- 카테고리 섹션 내 정렬 갱신, `updated:` 필드 업데이트.

## 기록
- `log.md` append:
  ```
  ## [YYYY-MM-DD] lint | weekly resynth
  - orphans: N (리스트 생략 가능)
  - contradictions: M
  - new cross-refs: K
  - updated notes: L
  - 세션 재합성으로 추가된 notes: P
  ```

## 원칙
- `raw/`는 절대 수정 금지.
- 삭제·병합은 사용자 확인 후.
- 불확실한 건 AskUserQuestion으로 명시적으로 물어본다.
