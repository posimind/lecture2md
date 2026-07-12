---
description: notes + filled + ingested 3원 병합 후 output 정책에 따라 docs/ 분할 저장
argument-hint: "chN"
---

# /lecture2md:merge $ARGUMENTS

`{{paths.build}}/$ARGUMENTS/` 의 `notes.md` + `practice_filled.*` +
`ingested/*.md` 를 병합하여 course.yaml `output` 정책에 따라
`{{paths.docs}}` 에 분할 저장하라.

## 진입 검증 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" validate
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" get output
```

notes.md 가 없으면 중단하고 `/lecture2md:make-notes $ARGUMENTS` 를 안내하라.

## 병합 규칙

1. **기본 골격은 notes.md** — 강사의 진행 순서(타임스탬프 순)를 유지한다.
2. **ingested 자료의 삽입 위치는 manifest 로 결정** (`slide_timeline` / 앵커 t):
   - 슬라이드 pdf: 해당 시간 구간 섹션의 슬라이드 정본으로 병합.
     notes 의 서술과 **중복되는 내용은 제거**하고 pdf 원문 표현을 우선.
   - 샘플 코드: 강사가 해당 코드를 다루는 시점 섹션에 "전체 코드" 서브섹션으로.
   - 보조 md: 관련 섹션 말미에 "참고 자료" 블록으로.
   - filled 실습물: 관련 섹션에서 링크 (`{{paths.assets}}` 에 최종본 사본 배치).
   - **manifest `unaligned` 목록의 자료는 삽입하지 말고** 목록을 사용자에게
     보고해 확인을 요청하라.
3. **충돌 우선순위**: 영상 실연 화면 > 부속 자료 원문 > 음성 설명.
   (자료가 구버전일 수 있음 — 불일치 지점은 `<!-- 불일치: ... -->` 주석 +
   본문에 ⚠️ 표기로 보고)
4. **provenance 유지**: 모든 통합 블록에 `<!-- src: ... -->` 출처 주석 유지.

## 분할 규칙 (output 정책)

5. `split: section` 이면 **H2 경계**로 파일 분할. `split: chapter` 면 챕터당
   1파일. 파일 크기가 `max_chars_per_file` 초과 시 가장 가까운 섹션 경계에서
   추가 분할.
6. 파일명은 `output.filename` 패턴 (`{ch}-{nn}-{slug}.md`, nn은 01부터).
   slug 는 **manifest sections 의 고정 슬러그**를 사용한다 — 임의 생성 금지.
   각 파일 **첫 줄**에 네비게이션:
   ```markdown
   [◀ 이전](ch1-01-overview.md) | [목차](index.md) | [다음 ▶](ch1-03-xxx.md)
   ```
   (첫 파일은 이전 생략, 마지막 파일은 다음 생략. 목차 링크는 항상 필수)
7. **docs/index.md 갱신**: 전체 목차(`toc_depth` 적용), 이 챕터의 파일들을
   섹션 제목·▶ 타임스탬프와 함께 등재. 헤더에 저작권 고지 유지 (§10.4):
   > 본 문서는 개인 학습용 내부 보관 자료입니다. 재배포를 금지합니다.

## 완료 후 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/verify_checks.py" $ARGUMENTS
```

를 실행해 결과를 보고하라. FAIL 항목이 있으면 이 커맨드 안에서 수정하고
재실행한다. REVIEW 는 보고만 하고 넘어간다 (Phase 4 일괄 처리).
