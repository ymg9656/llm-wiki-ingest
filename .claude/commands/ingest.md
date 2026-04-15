---
description: Run the Spring Batch ingest job — processes all pending session data
---

IngestJob을 실행합니다. Spring Batch 스타일 Reader/Processor/Aggregator/Writer 파이프라인으로 Claude Code 세션 로그를 chunk 단위로 수집·지식화합니다.

## 실행

Bash로 다음을 실행하세요:

```bash
python3 .wiki-ops/scripts/ingest_job.py
```

Job 내부 동작:
- SessionReader가 `config.yaml`의 `claude_roots` 각 경로 아래 `projects/*/*.jsonl` 을 스캔, 아직 cursor로 본 적 없는 슬라이스만 queue
- 작은 프로젝트부터 시간순으로 처리
- ~1000 라인 target으로 chunk packing (session 단위 원자성, project 경계에서 flush)
- 각 chunk는 `claude -p /ingest-chunk <id>` subprocess로 LLM 합성 호출
- Fail-fast: 실패 시 즉시 중단
- 무제한 run: Reader 고갈 시까지 계속. 상위 timeout은 scheduled task가 담당.

## 보고

Job 종료 후:
1. `.wiki-ops/manifest.json` 에서 마지막 run 엔트리 읽어 `processed_chunks`, `failed_chunks`, `status`, `reason` 요약
2. 로그 경로 `.wiki-ops/logs/ingest-YYYYMMDD.log` 의 마지막 20줄 표시
3. `failed_chunks > 0` 이면 실패한 chunk IDs 나열 + 해당 chunk의 `error` 필드 표시
4. 성공적으로 처리된 chunk 수가 0보다 크면, 처리된 프로젝트와 chunk 수를 간단히 요약

## 오류
Job이 non-zero exit면:
- 로그 마지막 50줄 확인
- 첫 번째 에러 원인을 사용자에게 명확히 보고
- 수정 방법 제안 (manifest 수동 편집, chunk retry 등)

사용자에게 다음 run 시점도 안내하세요 (매일 07:00 scheduled task).
