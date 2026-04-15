# Brain Wiki

개인 지식·판단·결정을 LLM이 유지보수하는 Obsidian vault.
Karpathy의 [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 개념을 기반으로 한다.

## 빠른 시작

1. **오늘의 결정/실패/경험**이 생기면 `raw/<category>/`에 마크다운으로 적는다.
   - 템플릿: `raw/decisions/_template.md` 등 각 폴더에 있음.
2. Claude Code에게 **"ingest 해줘"** 라고 말한다. LLM이 `notes/`에 합성, `index.md`/`log.md` 갱신.
3. 나중에 질문이 있으면 **"wiki에 물어봐: ..."** — LLM이 `index.md`부터 읽고 답한다.
4. 주기적으로 **"lint 해줘"** — LLM이 모순·stale·orphan 점검.

## 구조 개요

- `CLAUDE.md` — LLM용 schema (필수. LLM이 항상 먼저 읽음)
- `index.md` — 컨텐츠 카탈로그
- `log.md` — 시계열 operation 로그
- `raw/` — 원본 (불변)
- `notes/` — LLM 합성 결과

상세는 `CLAUDE.md` 참조.

## 원칙

- `raw/`는 절대 수정하지 않는다. 새 정보는 append.
- `notes/`는 LLM이 유지보수한다. 사람이 직접 수정해도 되지만 그때는 LLM에게 "이거 반영해서 다시 정리해줘"라고 말한다.
- Wikilink(`[[...]]`)로 cross-reference. Obsidian Graph View로 연결 상태 확인.
