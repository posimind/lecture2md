---
description: 이미 완성된 챕터 문서에 프레임 이미지를 증분 보강 (재생성 없이)
argument-hint: "chN"
---

# /lecture2md:add-frames $ARGUMENTS

make-notes 를 다시 돌리지 않고, **완성된 docs/ 문서에 프레임 이미지만
증분 삽입**한다. 앵커 계약 덕분에 가능하다 — 섹션 헤더 바로 아래 ▶ 링크의 `t`
(예외적으로 `[//]: # (v=N t=N)`)와 manifest `frames[].t` 가 같은 절대 타임라인을
쓰므로 삽입 위치가 결정론적으로 정해진다. 섹션 시간 목록은
`l2m.py anchors <문서.md>` 의 `t` 로 확인한다.

## 진입 검증 (필수)

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" validate
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/lib/l2m.py" get output.frame_images
```

`frame_images: none` 이면 스킵 보고 후 종료. 대상 챕터의 docs 파일이
없으면 중단하고 `/lecture2md:merge` 를 먼저 안내하라.

## 절차

1. **후보 선별·채택**: make-notes 와 같은 기준 —
   `${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/frames.md` 를 읽고
   따른다 (kind·OCR 로 후보 좁히기 → 열람 → A 시각 구조 / B 시연의 작업
   과정·결과 화면 → 같은 상태는 한 장). 이미 문서에 있는 이미지(`assets/frames/
   chN/t<초>.jpg` 링크)와 같은 상태의 프레임은 다시 넣지 않는다.
2. **본문 확인**: 채택한 프레임이 들어갈 섹션이 그 화면의 내용(명령·출력·코드)을
   이미 텍스트로 서술하고 있는지 본다. 이미지는 그 서술을 대신하지 않고 곁에
   붙는다 — 문단을 새로 쓰지 말고, 캡션이 "무엇을 하는 단계이고 화면에서 무엇을
   봐야 하는지" 를 말하게 한다. 캡션이나 덧붙이는 문장이 완결된 문장이면 course.yaml
   `style.register` 문체를 따른다 (`${CLAUDE_PLUGIN_ROOT}/skills/lecture2md/references/style.md`).
3. **삽입**: 프레임 t 가 속하는 섹션(해당 앵커 t ≤ frame.t < 다음 앵커 t)의
   docs 파일을 찾아, 섹션 안에서 해당 내용을 다루는 문단 근처에 삽입:
   ```markdown
   ![<이미지가 말하는 바 요약>](assets/frames/chN/t<초>.jpg)

   [//]: # (src: frame v=1 t=<초>)
   ```
   이미지 줄과 출처 숨김 주석 사이, 그리고 앞뒤 블록과의 사이는 빈 줄로 뗀다
   (붙이면 글자로 노출된다 — verify `숨김주석` FAIL).
   프레임 원본은 `{{paths.build}}/chN/frames/` 에서
   `{{paths.assets}}/frames/chN/t<초>.jpg` 로 복사한다.
4. **notes.md 미러링**: 같은 이미지 블록을 `{{paths.build}}/chN/notes.md` 의
   동일 앵커 섹션에도 삽입한다 — 이후 merge 재실행 시 이미지가 유실되지
   않게 하는 조치다.
5. **검증**: `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/verify_checks.py" $ARGUMENTS`
   — 프레임활용 검사가 INFO 로 바뀌고 깨진 링크가 없어야 한다.

## 완료 보고

후보 수 / 열람 수 / 채택 수(A·B 별) / 채택 목록(t · 기준 · 한 줄 사유) /
삽입 파일 목록 / verify 결과를 보고하라.
