# Brain Wiki

개인 지식·판단·결정을 LLM이 유지보수하는 Obsidian vault.
Karpathy의 [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 개념을 기반으로 한다.

## 사전 요구사항

- [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI (`claude` 바이너리) — 파이프라인이 `claude -p /ingest-chunk` subprocess 로 LLM 합성을 호출합니다.
- Python 3.9+
- (선택) [Obsidian](https://obsidian.md/) — vault 탐색·그래프뷰용. 파이프라인 자체는 Obsidian 없이도 동작합니다.

## 첫 실행 (clone 직후)

```bash
git clone https://github.com/ymg9656/llm-wiki-ingest.git my-wiki
cd my-wiki

# 1) per-user config 생성
cp .wiki-ops/config.yaml.example .wiki-ops/config.yaml
# claude_roots 등 필요 시 편집

# 2) 파이프라인 실행
python3 .wiki-ops/scripts/ingest_job.py
# 또는 Claude Code 세션 안에서:  /ingest
```

`.claude/commands/` 의 슬래시 커맨드(`/ingest`, `/ingest-chunk`, `/weekly-resynth`)는 이 repo 에 포함되어 있으므로 clone 만 해도 Claude Code 가 바로 인식합니다.

## 일상 사용

1. **오늘의 결정/실패/경험**이 생기면 `raw/<category>/`에 마크다운으로 적는다.
   - 템플릿: `raw/decisions/_template.md` 등 각 폴더에 있음.
2. Claude Code 세션에서 **`/ingest`** — reader/aggregator/writer 파이프라인이 세션 로그를 chunk 단위로 처리, `notes/`·`index.md`·`log.md` 자동 갱신.
3. 나중에 질문이 있으면 **"wiki에 물어봐: ..."** — LLM이 `index.md`부터 읽고 답한다.
4. 주 1회 **`/weekly-resynth`** — orphan·모순·stale·누락된 cross-reference 일괄 점검.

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
