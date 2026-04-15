---
name: LLM Wiki Schema
description: Obsidian vault를 LLM wiki로 운영하기 위한 schema/convention 문서. 사람과 LLM이 함께 co-evolve한다.
updated: 2026-04-14
---

# LLM Wiki Schema

이 문서는 Karpathy의 [LLM Wiki 개념](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)을 개인 "brain wiki"로 instantiate한 것이다. LLM(Claude)이 이 vault를 "disciplined maintainer"로서 관리하기 위한 규약을 정의한다.

## 1. 목적

- 사용자의 **판단·결정·실패·도메인 지식·패턴**을 구조화해 축적한다.
- 시간이 지남에 따라 wiki가 **compounding artifact**가 되도록 한다 — 매번 재발견하지 않고, 이미 합성된 지식 위에 쌓는다.
- 장기적으로 이 wiki는 "사용자의 판단력을 복제하는 agent"의 knowledge base가 된다.

## 2. 3-Layer Architecture

```
vault/
├── CLAUDE.md     ← schema (이 문서). LLM이 항상 먼저 읽는다.
├── README.md     ← 사람용 가이드
├── index.md      ← 컨텐츠 카탈로그 (카테고리별 링크 + 한 줄 요약)
├── log.md        ← 시계열 append-only 로그
│
├── raw/          ← 불변(immutable) 원본 소스
│   ├── decisions/    기술/아키텍처 결정 기록 (ADR 원본)
│   ├── failures/     실패·사고·장애 상세
│   ├── domain/       금융/규정/폐쇄망 등 도메인 원본
│   ├── patterns/     반복되는 판단 패턴
│   ├── sessions/     Claude Code 세션 로그 등 원본 대화
│   └── assets/       이미지, 스크린샷, 첨부
│
└── notes/        ← LLM이 합성한 wiki 페이지 (entity/concept 기반)
    ├── entities/     사람, 시스템, 프로젝트, 팀
    ├── concepts/     도메인 개념, 아키텍처 개념, 용어
    ├── decisions/    결정들의 종합·cross-reference (ADR 요약)
    ├── anti-patterns/ 실패에서 추출한 피해야 할 패턴
    └── sources/      개별 raw 문서에 대응하는 요약 페이지
```

**불변성**: `raw/`는 수정하지 않는다. 새 정보가 들어오면 `notes/`를 업데이트한다. raw는 append-only.

## 3. 파일 규약

### 파일명
- kebab-case 기본: `why-agent-teams-over-subagent.md`
- 한글 허용 (Obsidian·macOS 모두 한글 wikilink 지원): `인증서버-구축.md`
- 공백 → 하이픈, 특수문자 `[`, `]`, `(`, `)`, `:` 제거
- 날짜가 필요하면 prefix: `2026-04-14-kong-vs-custom-gateway.md`

### Frontmatter (모든 wiki 파일)
```yaml
---
title: 사람이 읽는 제목
type: decision | failure | domain | pattern | session | entity | concept | anti-pattern | source
tags: [kong, gateway, architecture]
created: 2026-04-14
updated: 2026-04-14
sources: [[raw/decisions/2026-04-14-kong-vs-custom-gateway]]
status: draft | active | archived
---
```

### Cross-reference
- Obsidian wikilink 사용: `[[notes/concepts/kong-api-gateway]]`
- LLM은 ingest 시점에 관련 페이지를 찾아 양방향 링크를 추가한다.

## 4. Operations

### Ingest (새 소스 들어왔을 때)
1. 소스를 `raw/<category>/`에 원본 그대로 저장.
2. LLM은 소스를 읽고 사용자와 takeaway를 논의.
3. `notes/sources/`에 요약 페이지 생성.
4. 관련 `notes/entities/`, `notes/concepts/`, `notes/decisions/`, `notes/anti-patterns/` 페이지를 찾아 업데이트(없으면 생성).
5. `index.md`에 새 페이지 등록.
6. `log.md`에 한 줄 append: `## [YYYY-MM-DD] ingest | 제목`
7. "하나의 소스가 10-15개 페이지를 건드릴 수 있다" — 충분히 cross-reference 할 것.

### Query (질문)
1. `index.md`를 먼저 읽어 관련 페이지 후보를 선정.
2. 후보 페이지들을 읽고 종합 답변. 인용 시 wikilink로.
3. 답변 중 재사용 가치가 있는 부분은 새 `notes/` 페이지로 filing.
4. `log.md`에 append: `## [YYYY-MM-DD] query | 질문 요약`

### Lint (주기적 점검)
다음을 확인:
- 모순되는 claim (두 페이지가 서로 다른 말을 하는지)
- Orphan page (어디서도 링크되지 않는 페이지)
- Stale claim (오래됐고 갱신 안 된 주장)
- Missing cross-reference (같은 개념인데 연결 안 된 경우)
- `index.md`와 실제 파일 시스템의 불일치
- `log.md`에 append: `## [YYYY-MM-DD] lint | 발견 사항`

## 5. raw/ 카테고리별 지침

| 카테고리 | 무엇을 담는가 | 템플릿 |
|---|---|---|
| `decisions/` | "왜 A 대신 B를 택했는가" — 맥락/선택지/결정/이유/리스크 | `_template.md` |
| `failures/` | 실패·사고·장애 — 타임라인/원인/영향/교훈 | `_template.md` |
| `domain/` | 금융 규정, 폐쇄망 제약, 산업 지식 등 장기 불변 지식 | `_template.md` |
| `patterns/` | "이 상황이면 이렇게 판단한다" — 반복되는 사고 패턴 | `_template.md` |
| `sessions/` | Claude Code 세션 로그, 회의록, 대화 원본 | 원본 그대로 |

## 6. notes/ 카테고리별 지침

- **entities/**: 고유명사 단위. 예: `kong-api-gateway.md`, `kingsman.md`, `electronic-financial-supervisory-regulations.md`
- **concepts/**: 일반명사/개념. 예: `closed-network-constraint.md`, `agent-teams-pattern.md`
- **decisions/**: `raw/decisions/`를 참조해 LLM이 합성한 ADR 요약. 여러 결정을 cross-ref.
- **anti-patterns/**: `raw/failures/`에서 추출한 "이렇게 하지 마라" 패턴.
- **sources/**: 개별 raw 파일 하나당 한 페이지 요약 + tag + wikilink.

## 7. LLM에게 주는 규칙

1. **항상 `CLAUDE.md`(이 문서)와 `index.md`를 먼저 읽는다.** 그 다음 관련 페이지.
2. **`raw/`를 수정하지 않는다.** 오타 수정조차 금지 — 원본 보존.
3. **한 소스는 여러 페이지를 건드린다.** Cross-reference를 게을리 하지 않는다.
4. **`index.md`와 `log.md`를 매 operation 후 갱신한다.**
5. **확실하지 않으면 사용자에게 묻는다.** 특히 새 카테고리 생성, 기존 결정과 충돌하는 내용, 애매한 분류.
6. **한국어로 작성한다.** 사용자 입력이 한국어이므로 notes도 한국어 기본. 기술 용어는 원문 영어 유지.
7. **날짜는 절대 날짜로 기록한다.** "이번 주" → "2026-04-14 주".

## 8. 참고

- 원본 개념: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f
- Obsidian Web Clipper, Graph View, Dataview, Marp 활용 권장.
- 규모가 커지면 `qmd` 같은 로컬 markdown 검색 도구 도입 검토.
