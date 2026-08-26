# 강좌 워크스페이스 — lecture2md

이 디렉토리는 lecture2md 플러그인으로 처리하는 **강좌 하나의 소모성
워크스페이스**다. 도구 개선은 플러그인 저장소에, 강좌별 차이는 course.yaml 에.

## 경로 규율 (절대 원칙)

- **sources/ 는 손대지 않고, build/ 는 지워도 되고, docs/ 만 밖으로 나간다.**
- 경로는 course.yaml `paths:` 가 정본 — 하드코딩 금지.

## 작업 흐름

```
preprocess.sh all          # 터미널에서 — 다운로드·전사·정렬 (세션 밖, 장시간)
/lecture2md:ingest chN     # 참조 자료 정규화 → build/chN/ingested/
/lecture2md:fill-materials chN  # 빈칸 실습을 영상 근거로 채움 → ingested/ (없으면 스킵)
/lecture2md:make-notes chN # 강의 노트 생성 → build/chN/notes.md
/lecture2md:merge chN      # 3원 병합 + 분할 → docs/
/lecture2md:verify chN     # 결정론 검사 + LLM 의미 검사
```

- 한 Claude Code 세션 = 한 챕터 (단원 단위 세션).
- ch1 파일럿으로 규칙·비용을 보정한 뒤 `run_batch.sh ch2 chN` 으로 배치.
- 커맨드는 항상 네임스페이스 표기(`/lecture2md:merge`)로 호출.

## 계약 요약

- 전처리 산출물은 `build/chN/manifest.json` 으로만 소비 (파일명 파싱 금지).
- 섹션 앵커: `## 제목 <!-- v=1 t=3734 -->` + 다음 줄 `[▶ 1:02:14](https://youtu.be/ID?t=3734)`
- 슬러그는 manifest 고정 — `l2m.py sections-sync` 로만 갱신.
- 통합 블록마다 `<!-- src: ... -->` provenance 주석.
- **docs/ 는 챕터당 1파일** (`output.split: chapter`). 크기가
  `max_chars_per_file` 을 넘을 때만 H2 경계에서 추가 분할.
- **한 문단 = 한 줄, 한 리스트 항목 = 한 줄** — 문단을 80자·화면 폭으로 끊지
  말 것. (이 CLAUDE.md 같은 소스 파일의 하드 랩은 산출물 본보기가 아니다.)

## 버전 관리

- 커밋: course.yaml · CLAUDE.md · docs/
- ignore: build/ 전체. sources/ 는 LFS 또는 외부 경로.

## 저작권

docs/ 는 개인 학습용 내부 보관 한정 — 재배포 금지.

---

## 강좌 오버라이드

<!-- 이 강좌에만 적용되는 규칙·용어·주의사항을 아래에 추가 -->
