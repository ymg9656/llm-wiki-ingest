---
description: Ingest one chunk from manifest.json into the wiki (called by IngestJob)
argument-hint: <chunk-id>
---

당신은 이 vault의 disciplined maintainer입니다. 한 개의 chunk를 CLAUDE.md §4 Ingest 규약에 따라 처리합니다. 이 커맨드는 `ingest_job.py`가 subprocess로 호출하는 단위입니다.

## 입력
- 인자: `$ARGUMENTS` 는 chunk ID (예: `chunk-20260414-070301-0001`). 공백이나 추가 텍스트가 있어도 첫 번째 토큰을 chunk ID로 사용.
- 상태: `.wiki-ops/manifest.json` 의 `chunks[]` 에 해당 chunk가 `status: staged`로 존재해야 함.
- 원본: 해당 chunk의 `stage_file` 경로에 markdown 파일이 존재.

## 절차

### 1. 사전 확인
1. `CLAUDE.md`, `index.md` (최근 40줄) 읽기
2. `.wiki-ops/manifest.json` 읽어서 chunk 찾기:
   ```bash
   python3 .wiki-ops/scripts/query_chunk.py $ARGUMENTS
   ```
   - `status == "ingested"` → 이미 처리됨. 즉시 종료 (exit 0, 멱등).
   - `status != "staged"` → 에러 출력 후 non-zero exit.
3. `stage_file` 경로의 markdown 읽기

### 2. 원본 보존 (raw/sessions)
- stage 파일을 `raw/sessions/<chunk-id>-<project>.md` 로 이동 (mv, not copy)
- frontmatter의 `status: staged` → `status: active` 로 변경 (원본 내용은 절대 수정 금지)

### 3. 지식 합성 (notes/)
chunk 내용에서 **의미 있는 결정 / 실패 / 학습 / 도메인 지식 / 반복 패턴**만 선별:

1. `notes/sources/<chunk-id>-<project>.md` 생성
   - frontmatter: `type: source`, `tags: [...]`, `created: YYYY-MM-DD`, `sources: [[raw/sessions/...]]`, `chunk_id`, `status: active`
   - 본문: 3~10줄 요약. 건질 게 없으면 이 파일 생성 생략.
2. 관련 `notes/entities/` 업데이트 (언급된 프로젝트·시스템·사람)
3. 관련 `notes/concepts/` 업데이트 (새 개념·용어)
4. 관련 `notes/decisions/` 업데이트 (ADR 대상)
5. 관련 `notes/anti-patterns/` 업데이트 (실패·교훈)
6. 양방향 `[[wikilink]]` 보강

판단 원칙:
- raw는 절대 수정 금지
- 분류 애매한 건 notes/sources에만 남김 (강제로 entity/concept 만들지 말 것)
- 한 chunk는 여러 페이지를 건드릴 수 있음 — cross-reference 게을리 하지 말 것
- 한국어 기본, 기술 용어는 영어 유지

### 4. index.md 등록
- 새로 생성한 notes 페이지를 해당 카테고리 섹션에 `- [[wikilink]] — 한 줄 요약` 추가
- `updated: YYYY-MM-DD` 필드 갱신

### 5. log.md append
```
## [YYYY-MM-DD] ingest | chunk <chunk-id> — <project>
- raw: raw/sessions/<chunk-id>-<project>.md
- notes: <리스트 또는 "없음">
```

### 6. manifest 갱신 (필수, 반드시 이 스텝으로 종료)
chunk 상태를 원자적으로 ingested로 마킹:

```bash
python3 .wiki-ops/scripts/chunk_commit.py mark-ingested <chunk-id> \
  --raw-sessions "raw/sessions/<chunk-id>-<project>.md" \
  --notes-touched "notes/sources/<chunk-id>-<project>.md,notes/entities/foo.md,..."
```

- `--raw-sessions` 는 3단계에서 이동한 실제 경로 (쉼표 구분 가능).
- `--notes-touched` 는 3~4단계에서 생성/수정한 notes 파일들. 없으면 빈 문자열.
- 이 호출이 non-zero exit면 여러분도 non-zero exit로 종료.

## 실패 처리
분류 불가, 기존 결정과 충돌, 민감 정보 의심 등으로 처리할 수 없으면:

```bash
python3 .wiki-ops/scripts/chunk_commit.py mark-failed <chunk-id> \
  --error "<한 줄 사유>"
```

그 후 non-zero exit로 종료. Writer가 Job을 중단시킴 (fail-fast).

## 출력
마지막에 한 줄 요약만:
```
ingest-chunk <chunk-id>: raw=<count> notes=<count> ok
```
