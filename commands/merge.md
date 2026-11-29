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
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" get style.register
```

notes.md 가 없으면 중단하고 `/lecture2md:make-notes $ARGUMENTS` 를 안내하라.

## 병합 규칙

1. **기본 골격은 notes.md** — 강사의 진행 순서(타임스탬프 순)를 유지한다.
2. **ingested 자료의 삽입 위치는 manifest 로 결정** (`slide_timeline` / 앵커 t):
   - 슬라이드 pdf: 해당 시간 구간 섹션의 슬라이드 정본으로 병합.
     notes 의 서술과 **중복되는 내용은 제거**하고 pdf 원문 표현을 우선.
   - 샘플 코드: 강사가 해당 코드를 다루는 시점 섹션에 "전체 코드" 서브섹션으로.
   - 보조 md: 관련 섹션 말미에 "참고 자료" 블록으로.
   - **완성된 실습 자료 (`role: fill`)**: 링크로 끝내지 말고 **본문에 코드
     블록으로 통합**한다 — 강사가 그 셀을 다루는 시점 섹션에 완성 코드 + 실행
     결과 + 코드 블록 뒤 `[//]: # (src: notebooks/ch1.ipynb cell.7)` provenance. 완성본 파일
     사본은 `{{paths.assets}}` 에 두고 해당 섹션에서 "실습 파일" 링크로
     **병기**한다. 링크만 남기면 verify `실습완성` 검사가 FAIL 로 잡는다.
     - 코드 블록에서 기계 앵커 주석 줄(`# <!-- v=1 t=… --> 강사 구현 … [화면]`)은
       걷어낸다 — 독자용이 아니다. 대신 셀에 `# NOTE: 영상 미등장`,
       `# ⚠ 영상과 다름:`, `# ⚠ 문구 추정`, `# ⚠ 원본 파손 복구:` 가 있으면
       코드 블록 **바로 뒤에 독자에게 보이는** `> ⚠️ …` 인용 블록으로 옮긴다
       (무엇이 영상 근거가 아닌지 한 줄로). 숨김 주석 `[//]: # (불일치: …)` 만
       남기면 렌더링에서 사라져 독자는 지어낸 코드를 강사 실습으로 읽는다 —
       verify `실습완성` 이 REVIEW 로 잡는다.
     - 셀 태그 `no-video` 가 붙은 (비워 둔) 셀은 싣지 않는다.
     - 노트북에 저장된 실행 출력(text)은 `> 출력:` 인용 블록으로 코드 뒤에
       싣는다. 출력이 하나도 반영되지 않으면 verify REVIEW.
   - **manifest `unaligned` 목록의 자료는 삽입하지 말고** 목록을 사용자에게
     보고해 확인을 요청하라.
3. **충돌 우선순위**: 영상 실연 화면 > 부속 자료 원문 > 음성 설명.
   (자료가 구버전일 수 있음 — 불일치 지점은 `[//]: # (불일치: ...)` 숨김 주석 +
   본문에 ⚠️ 표기로 보고)
4. **provenance 유지**: 모든 통합 블록 뒤에 `[//]: # (src: ...)` 출처 숨김 주석 유지
   — 빈 줄로 분리된 독립 줄, 괄호가 들어가면 큰따옴표 `[//]: # "src: … (…)"`
   (SKILL.md §숨김 주석 규칙). 표·목록·인용 안에 넣지 말고 그 블록 바로 뒤에 둔다.

## 원시 HTML 금지 (필수)

docs 는 HTML 을 끈 뷰어에서도 읽힌다 — 원시 HTML 은 `&lt;a id=…&gt;` 처럼 글자로
노출된다 (SKILL.md §원시 HTML 금지). verify `원시HTML`·`숨김주석` 이 FAIL 로 잡는다.

- **`<a id="…"></a>` 를 넣지 않는다.** 섹션 링크는 헤더 자동 앵커로 건다 (9번).
- **헤더 끝에 `<!-- v=… t=… -->` 를 붙이지 않는다.** 섹션 시간은 헤더 바로 다음 줄의
  ▶ 링크가 정본이다 (SKILL.md §앵커 스펙).
- notes.md·ingested 에서 옛 형식(`<!-- src: … -->`, 헤더 끝 `<!-- v= t= -->`)이 오면
  병합하면서 새 형식으로 옮긴다: 출처는 블록 뒤 숨김 주석, 헤더 끝 앵커는 삭제
  (▶ 링크가 없거나 시간이 다르면 헤더 바로 아래 `[//]: # (v=1 t=…)`), 표·문장 안의
  `<!-- v=1 t=… -->` 는 보이는 `[▶ h:mm:ss](https://youtu.be/ID?t=…)`.

## 서식 규칙 (필수)

5. **한 문단 = 한 줄, 한 리스트 항목 = 한 줄.** 문단을 80자·화면 폭 같은 임의
   기준으로 끊지 말 것 (SKILL.md §마크다운 서식). notes.md·ingested 에서
   가져온 블록이 하드 랩되어 있으면 **병합하면서 한 줄로 이어 붙인다**
   (문단 경계인 빈 줄은 유지). 이 커맨드 문서를 포함한 지시 문서들은 소스
   파일이라 하드 랩되어 있지만, 산출물의 서식 본보기가 아니다.
   `verify_checks.py` 의 `하드랩` 검사가 FAIL 로 잡는다.

**문체**: docs 본문은 course.yaml `style.register` 문체 하나로 맞춘다 (기본 `polite` =
합니다체). notes.md·ingested 에서 가져온 서술과 merge 가 새로 쓰는 문장(`> ⚠️ …`
안내, index.md 가 있으면 그 소개 문장)이 다른 문체면 **병합하면서 어미를 맞춘다** — 뜻·분량은
그대로. 따옴표 인용·원문 인용 블록·코드·헤더·명사형 조각은 손대지 않는다. 정본은
`${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/style.md`. verify `문체` 검사가
섞인 문서를 REVIEW 로 잡는다.

## 분할 규칙 (output 정책)

6. **기본은 `split: chapter` — 챕터당 1파일이다.** 섹션 수가 많다고 파일을
   쪼개지 말 것. 파일을 나누는 유일한 기준은 크기다: 병합 결과가
   `max_chars_per_file` (기본 60,000자)을 넘을 때만 가장 가까운 **H2 경계**에서
   추가 분할한다. `split: section` 이 명시된 경우에만 H2 단위로 분할한다.
7. 파일명은 `output.filename` 패턴 (`{ch}-{nn}-{slug}.md`, nn은 01부터).
   - `split: chapter` 로 분할이 없으면 `{nn}`=01 하나. `{slug}` 는 manifest
     `doc_slug` 가 있으면 그것을, 없거나 null 이면 `sections` 의 **첫 섹션
     슬러그**를 쓴다. (`doc_slug` 는 마크 여러 개가 합쳐진 챕터에만 있다 — 그
     챕터의 첫 섹션은 첫 마크일 뿐이라 문서 전체를 대표하지 못한다.)
   - 분할이 발생하면 01 은 위 규칙, 02, 03… 은 각 조각의 첫 섹션 고정 슬러그.
   - slug 는 **manifest 의 `doc_slug`·sections 고정 슬러그**만 사용한다 — 임의 생성 금지.
   - `doc_slug` 가 있으면 문서 H1 도 manifest `title` 이다. notes.md 의 H1 이 다르면
     (챕터 제목을 make-notes 뒤에 다시 정한 경우) 병합하면서 `title` 로 맞춘다 —
     verify `제목` 이 파일명·H1 불일치를 REVIEW 로 잡는다.
   각 파일 **첫 줄**에 네비게이션 (챕터당 1파일이면 인접 **챕터** 문서를 가리킨다):
   ```markdown
   [◀ 이전](ch1-01-overview.md) | [목차](index.md) | [다음 ▶](ch3-01-xxx.md)
   ```
   (첫 파일은 이전 생략, 마지막 파일은 다음 생략. 목차 링크는 index 를 만들 때 필수)
8. **index 여부 판정** — 문서를 쓴 뒤:
   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" index-policy
   ```
   `index` 가 false 면 (기본 `output.index: auto` 에서 챕터 문서가 하나뿐일 때)
   docs/index.md 를 만들지 않는다 (예전 것이 있으면 지운다). 대신 네비게이션 줄에서
   `[목차](index.md)` 를 빼고 — 이전·다음도 없으면 네비게이션 줄 자체를 생략 — index
   에 있던 고지와 원본 영상 링크를 각 문서 머리말(H1 아래, 첫 H2 앞)에 둔다:
   ```markdown
   > 원본 영상: <https://youtu.be/VIDEO_ID> (채널). 본 문서는 개인 학습용 내부 보관 자료입니다. 재배포를 금지합니다.
   ```
   `index` 가 true 면 9번으로.
9. **docs/index.md 갱신**: 전체 목차(`toc_depth` 적용). 챕터당 1파일이면 챕터
   문서 링크 아래에 그 챕터의 H2 섹션들을 앵커 링크(`파일.md#헤더-앵커`)와
   ▶ 타임스탬프로 등재한다. **앵커는 직접 만들지 말고** 문서를 쓴 뒤
   `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" anchors {{paths.docs}}/<파일>.md`
   가 주는 `id` 를 그대로 쓴다 (GFM 자동 앵커 — 같은 헤더 텍스트가 겹치면 `-1`
   접미사까지 반영돼 있다). manifest `sections[].slug` 는 파일명용이지 앵커가
   아니다. 문서 안 상호 참조 링크(`#…`)도 같은 id 로. 헤더에 저작권 고지 유지 (§10.4):
   > 본 문서는 개인 학습용 내부 보관 자료입니다. 재배포를 금지합니다.

## 완료 후 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/verify_checks.py" $ARGUMENTS
```

를 실행해 결과를 보고하라. FAIL 항목이 있으면 이 커맨드 안에서 수정하고
재실행한다. REVIEW 는 보고만 하고 넘어간다 (Phase 4 일괄 처리).
