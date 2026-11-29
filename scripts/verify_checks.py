#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""결정론 검증 (§8.6 1단) — 기계로 검사 가능한 것은 전부 여기서.

검사: 원본불변 / 분할무결성(상대 링크·문서 안 앵커) / 앵커형식 / provenance / 분량·커버리지
      / 시크릿 / 하드랩 / 원시HTML·숨김주석 / 실습완성(잔여 빈칸·구문·미정의 이름·근거
      표식·가시 경고·출력 반영)
exit code: PASS(0) / REVIEW(1) / FAIL(2)  — run_batch.sh 의 게이트.

결과는 build/logs/verify-chN.json 에 기록하고, REVIEW 항목은
build/logs/review-chN.md 에 누적한다 (Phase 4 일괄 처리 대상).

사용: verify_checks.py chN [--workspace PATH]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import (  # noqa: E402
    notes_ratio,
    DEVIATION_RE,
    LEGACY_SRC_RE,
    NOTE_NO_VIDEO_RE,
    PLAY_ANY_RE,
    PLAY_LINK_RE,
    atx_heading,
    detect_blanks,
    doc_files,
    drop_ignored,
    effective_span,
    fence_mask,
    fill_audit,
    find_workspace,
    heading_ids,
    hidden_note_problems,
    ignore_ranges,
    index_policy,
    iter_files,
    load_course,
    norm_text,
    notebook_code_cells,
    parse_hidden_note,
    parse_transcript,
    raw_html,
    resolve_materials,
    section_mark,
    sha256_file,
    slugify,
    src_notes,
    syntax_errors,
    transcript_metrics,
    transcript_violations,
    undefined_names,
    video_ids,
)

BUCKET_SEC = 600  # 커버리지 버킷 = 10분
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")

SECRET_PATTERNS = [
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9-_]{20,}\b")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9]{40,}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("generic-secret", re.compile(
        r"(?i)\b(?:api[_-]?key|secret|token|password|passwd)\b[\"']?\s*[:=]\s*"
        r"[\"']([^\"'\s]{16,})[\"']")),
]
PLACEHOLDER_RE = re.compile(r"(?i)^[x*<{$#-]+$|your|example|placeholder|dummy|redacted|change_?me")


class Report:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, level: str, check: str, msg: str, **extra):
        self.items.append({"level": level, "check": check, "msg": msg, **extra})

    def fail(self, check, msg, **kw):
        self.add("FAIL", check, msg, **kw)

    def review(self, check, msg, **kw):
        self.add("REVIEW", check, msg, **kw)

    def info(self, check, msg, **kw):
        self.add("INFO", check, msg, **kw)

    @property
    def exit_code(self) -> int:
        levels = {i["level"] for i in self.items}
        return 2 if "FAIL" in levels else (1 if "REVIEW" in levels else 0)


def ch_doc_files(course: dict, ch: str) -> list[Path]:
    return doc_files(course, ch)


# ── 검사 1: 원본 불변 ───────────────────────────────────────────────────

def check_sources(rep: Report, course: dict):
    src = Path(course["paths"]["sources"])
    snap_path = Path(course["paths"]["build"]) / "sources.hashes.json"
    if not snap_path.exists():
        rep.review("원본불변", "sources 해시 스냅샷 없음 — `l2m.py snapshot-sources` 실행 필요")
        return
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    current = {f.relative_to(src).as_posix(): sha256_file(f) for f in iter_files(src)}
    for k in sorted(snap):
        if k not in current:
            rep.fail("원본불변", f"sources 파일 삭제됨: {k}")
        elif snap[k] != current[k]:
            rep.fail("원본불변", f"sources 파일 변경됨: {k}")
    added = sorted(set(current) - set(snap))
    if added:
        rep.review("원본불변", f"스냅샷 이후 추가된 파일 {len(added)}개 (스냅샷 갱신 검토): {added[:5]}")


# ── 검사 2: 분할 무결성 ─────────────────────────────────────────────────

NOTICE_KEY = "재배포"   # 저작권 고지 (§10.4) — "재배포를 금지합니다" 류 문구의 핵심어


def doc_head(text: str) -> str:
    """머리말 = 첫 H2 앞까지 (펜스 밖 기준)."""
    lines = text.splitlines()
    mask = fence_mask(lines)
    for i, ln in enumerate(lines):
        h = None if mask[i] else atx_heading(ln)
        if h and h[0] >= 2:
            return "\n".join(lines[:i])
    return text


def check_split(rep: Report, course: dict, ch: str, files: list[Path], manifest: dict):
    docs = Path(course["paths"]["docs"])
    index = docs / "index.md"
    if not files:
        rep.fail("분할무결성", f"{ch} 산출 문서가 없습니다 ({docs})")
        return
    policy = index_policy(course)
    why = ("output.index: " + str(course["output"].get("index")).lower() if policy["mode"] == "explicit"
           else f"auto — 챕터 {policy['chapters']}개·챕터 문서 {len(policy['docs'])}개")
    if policy["index"]:
        if not index.exists():
            rep.fail("분할무결성", f"docs/index.md 없음 ({why})")
        else:
            idx_text = index.read_text(encoding="utf-8")
            for f in files:
                if f.name not in idx_text:
                    rep.fail("분할무결성", f"index.md 에 누락: {f.name}")
            if NOTICE_KEY not in idx_text:
                rep.review("분할무결성", "index.md 에 재배포 금지 고지 없음")
    else:
        # 목차 파일이 없으면 index 에 있던 고지·원본 영상 링크는 각 문서 머리말이 맡는다
        if index.exists():
            rep.review("분할무결성", f"index 를 만들지 않는 강좌인데({why}) docs/index.md 가 남아 있음 "
                                    f"— 지우거나 output.index: true")
        vids = set(video_ids(course, [manifest] if manifest else []).values())
        for f in files:
            head = doc_head(f.read_text(encoding="utf-8"))
            if NOTICE_KEY not in head:
                rep.review("분할무결성", f"{f.name}: index 가 없는데({why}) 머리말에 재배포 금지 고지 없음")
            if vids and not any(v in head for v in vids):
                rep.review("분할무결성", f"{f.name}: index 가 없는데({why}) 머리말에 원본 영상 링크 없음")

    # 과분할: split=chapter 인데 크기 이유 없이 여러 파일로 쪼갠 경우
    split = course["output"].get("split", "chapter")
    max_chars = course["output"].get("max_chars_per_file", 60000)
    total_chars = sum(len(f.read_text(encoding="utf-8")) for f in files)
    if split == "chapter" and len(files) > 1:
        # H2 경계가 균등하지 않으므로 필요 조각 수 + 1 까지는 허용
        allowed = 1 if total_chars <= max_chars else -(-total_chars // max_chars) + 1
        if len(files) > allowed:
            rep.fail("분할무결성",
                     f"{ch}: split=chapter 인데 {len(files)}개 파일로 분할됨 "
                     f"(총 {total_chars:,}자, max_chars_per_file {max_chars:,} 기준 "
                     f"최대 {allowed}개) — 크기 초과분만 H2 경계에서 나눌 것")

    for f in files:
        text = f.read_text(encoding="utf-8")
        head = "\n".join(text.splitlines()[:5])
        if policy["index"] and "(index.md)" not in head:
            rep.review("분할무결성", f"{f.name}: 상단 index 링크 없음")
        # 모든 상대 링크 검사 (외부 URL·순수 앵커 제외)
        for m in MD_LINK_RE.finditer(text):
            target = m.group(1)
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target_path = target.split("#")[0]
            if not target_path:
                continue
            resolved = (f.parent / unquote(target_path)).resolve()
            if not resolved.exists():
                rep.fail("분할무결성", f"{f.name}: 깨진 상대 링크 → {target}")
        # prev/next 는 상대 링크 검사로 커버되지만 체인 연결성도 확인
    # 파일 순서 체인: i번째 파일이 i+1번째를 next 로 가리키는지 (있을 때만)
    for i, f in enumerate(files):
        head = "\n".join(f.read_text(encoding="utf-8").splitlines()[:5])
        linked = {m.group(1) for m in MD_LINK_RE.finditer(head)}
        if i + 1 < len(files) and files[i + 1].name not in linked:
            rep.review("분할무결성", f"{f.name}: next 링크가 {files[i + 1].name} 를 가리키지 않음")
        if i > 0 and files[i - 1].name not in linked:
            rep.review("분할무결성", f"{f.name}: prev 링크가 {files[i - 1].name} 를 가리키지 않음")
    check_fragments(rep, files, index)


def check_doc_title(rep: Report, course: dict, ch: str, files: list[Path], manifest: dict):
    """마크가 합쳐진 챕터(manifest doc_slug)는 파일명과 H1 이 같은 챕터 제목에서 나온다.

    둘은 서로 다른 단계가 만든다 — 파일명은 merge 가 doc_slug 로, H1 은 make-notes 가.
    챕터 제목을 다시 정했는데(course.yaml chapters: 제목 고정·--confirm) 한쪽만 따라가면
    목차의 링크 이름과 문서 제목이 어긋난다.
    """
    slug = manifest.get("doc_slug")
    # split: section 은 파일마다 섹션 슬러그라 doc_slug 를 쓰지 않는다 (merge 규칙 7)
    if not slug or not files or course["output"].get("split", "chapter") != "chapter":
        return
    first = files[0]
    try:
        want = course["output"]["filename"].format(ch=ch, nn="01", slug=slug)
    except (KeyError, IndexError, ValueError):
        want = None
    if want and first.name != want:
        rep.review("제목", f"{first.name}: 파일명이 챕터 제목 슬러그(manifest doc_slug)와 다름 "
                         f"— 기대 {want} (챕터를 다시 확정했으면 merge 를 다시 실행)")
    lines = first.read_text(encoding="utf-8").splitlines()
    mask = fence_mask(lines)
    h1 = next((h[1].strip() for i, ln in enumerate(lines)
               if not mask[i] and (h := atx_heading(ln)) and h[0] == 1), None)
    title = manifest.get("title") or slug
    if h1 is None:
        rep.review("제목", f"{first.name}: H1 없음 — 챕터 제목 '{title}'")
    elif slugify(h1) != slug:
        rep.review("제목", f"{first.name}: H1 '{h1}' 이 챕터 제목 '{title}' 과 다름 "
                         f"— 파일명(doc_slug)과 어긋남 (H1 은 manifest title 을 그대로 쓴다)")


def check_fragments(rep: Report, files: list[Path], index: Path):
    """`문서.md#앵커` · `#앵커` 의 앵커가 대상 문서의 헤더 자동 앵커(GFM)로 존재하는가.

    `<a id>` 를 넣지 않으므로 링크는 렌더러가 헤더 텍스트로 만드는 id 에만 걸린다 —
    헤더를 손으로 고치면 id 가 바뀌어 index 링크가 조용히 끊긴다. index.md 는 이
    챕터 문서로 가는 링크만 본다 (다른 챕터는 그 챕터의 verify 가 본다).
    """
    nfc = lambda s: unicodedata.normalize("NFC", s)  # noqa: E731
    cache: dict[Path, set[str]] = {}
    chapter = {f.resolve() for f in files}
    for f in [*files, *([index] if index.exists() else [])]:
        broken = []
        lines = f.read_text(encoding="utf-8").splitlines()
        mask = fence_mask(lines)
        for i, line in enumerate(lines):
            if mask[i]:
                continue
            for m in MD_LINK_RE.finditer(line):
                path_part, sep, frag = m.group(1).partition("#")
                if not sep or not frag or path_part.startswith(("http://", "https://", "mailto:")):
                    continue
                dest = f.resolve() if not path_part else (f.parent / unquote(path_part)).resolve()
                if (f == index and dest not in chapter) or dest.suffix != ".md" or not dest.exists():
                    continue  # 파일 자체가 없으면 상대 링크 검사가 잡는다
                if dest not in cache:
                    cache[dest] = heading_ids(dest.read_text(encoding="utf-8"))
                if nfc(unquote(frag)) not in cache[dest]:
                    broken.append(m.group(1))
        if broken:
            rep.fail("분할무결성",
                     f"{f.name}: 대상 문서에 없는 앵커로 가는 링크 {len(broken)}개 "
                     f"(첫: {broken[0]}) — 헤더 자동 앵커는 `l2m.py anchors <문서>` 의 id 를 "
                     f"쓸 것 (기존 <a id> 문서는 `l2m.py migrate-html`)")


# ── 검사 3: 앵커 형식 ───────────────────────────────────────────────────
#
# 섹션 시간은 헤더 바로 아래 ▶ 링크가 정본이다 (`[▶ 0:06:07](https://youtu.be/ID?t=367)`).
# v(강좌 영상 번호)는 링크의 영상 ID 를 course.yaml videos 에 대조해 얻는다. ▶ 링크로
# 표현할 수 없을 때만 헤더 아래 `[//]: # (v=N t=N)` 가 시간을 정한다.

def check_anchors(rep: Report, course: dict, ch: str, files: list[Path], manifest: dict):
    n_videos = len(course["videos"])
    video = manifest.get("video", {})
    vid, t0, t1 = video.get("id", ""), video.get("t_start", 0), video.get("t_end", 10**9)
    index_of = {v: k for k, v in video_ids(course, [manifest] if manifest else []).items()}
    total_anchors = 0
    header_ts: list[int] = []

    for f in files:
        lines = f.read_text(encoding="utf-8").splitlines()
        mask = fence_mask(lines)
        bad_play: set[int] = set()
        for i, line in enumerate(lines):
            if mask[i]:
                continue
            for m in PLAY_ANY_RE.finditer(line):   # 문서 어디서든 (표 안 근거 링크 포함)
                if "youtu" in m.group(1) and not PLAY_LINK_RE.match(m.group(0)):
                    bad_play.add(i)
                    rep.fail("앵커형식", f"{f.name}:{i + 1}: ▶ 링크 문법 오류: {m.group(0)[:60]}")
        file_header_ts: list[int] = []
        for i, line in enumerate(lines):
            h = None if mask[i] else atx_heading(line)
            if not h or h[0] not in (2, 3):
                continue
            ln = i + 1
            mark = section_mark(lines, i, mask)
            if not mark:
                continue                         # 시간 표지가 없는 헤더 (참고 자료 등)
            for b in mark["bad"]:
                if b["line"] not in bad_play:
                    rep.fail("앵커형식", f"{f.name}:{b['line'] + 1}: {b['msg']}")
            if mark["t"] is None:
                continue
            total_anchors += 1
            t, link = mark["t"], mark["link"]
            v = mark["v"] if mark["v"] is not None else index_of.get(link["id"]) if link else None
            if v is None:
                rep.fail("앵커형식", f"{f.name}:{ln}: ▶ 링크 영상 ID {link['id']} 가 "
                                    f"course.yaml videos 에 없음")
            elif not (1 <= v <= n_videos):
                rep.fail("앵커형식", f"{f.name}:{ln}: v={v} 범위 밖 (videos {n_videos}개)")
            if not (t0 - 90 <= t <= t1 + 90):
                rep.review("앵커형식", f"{f.name}:{ln}: t={t} 가 챕터 구간 [{t0},{t1}] 밖")
            file_header_ts.append(t)
            if not link:
                rep.review("앵커형식", f"{f.name}:{ln}: 섹션 헤더에 ▶ 타임스탬프 링크 없음")
                continue
            if vid and link["id"] != vid:
                rep.fail("앵커형식", f"{f.name}:{ln}: ▶ 링크 영상 ID 불일치 ({link['id']} ≠ {vid})")
            if abs(link["t"] - t) > 5:
                rep.review("앵커형식", f"{f.name}:{ln}: ▶ 링크 t={link['t']} ≠ 앵커 t={t}")
        if any(b < a for a, b in zip(file_header_ts, file_header_ts[1:])):
            rep.review("앵커형식", f"{f.name}: 섹션 앵커 시간이 단조 증가하지 않음")
        header_ts += file_header_ts

    if total_anchors == 0:
        rep.fail("앵커형식", f"{ch} 문서에 섹션 시간 표지가 하나도 없음 — "
                            f"섹션 헤더 바로 다음 줄에 [▶ h:mm:ss](https://youtu.be/ID?t=초)")
    if any(b < a for a, b in zip(header_ts, header_ts[1:])):
        rep.review("앵커형식", "파일 순서 전체에서 섹션 앵커 시간이 단조 증가하지 않음")
    return header_ts


# ── 검사 4: provenance ─────────────────────────────────────────────────

def check_provenance(rep: Report, course: dict, ch: str, files: list[Path]):
    build = Path(course["paths"]["build"])
    ingested_dir = build / ch / "ingested"
    docs_srcs = set()
    for f in files:
        docs_srcs |= set(src_notes(f.read_text(encoding="utf-8")))

    if not ingested_dir.exists():
        rep.info("provenance", "ingested/ 없음 — 참조 자료가 없는 챕터")
        return
    for ing in sorted(ingested_dir.glob("*.md")):
        srcs = set(src_notes(ing.read_text(encoding="utf-8")))
        if not srcs:
            rep.review("provenance", f"{ing.name}: 출처 표지 [//]: # (src: ...) 없음")
            continue
        # 원 출처 기준 대조: ingested 자료의 출처가 docs 어디에도 없으면 통합 누락 의심
        if not (srcs & docs_srcs) and not any(
            s.split(" p.")[0] in d for s in srcs for d in docs_srcs
        ):
            rep.review("provenance",
                       f"{ing.name}: 이 자료의 출처가 docs 에 반영되지 않음 (통합 누락 의심)")


# ── 검사 5: 전사 품질 (문서 신뢰의 뿌리) ────────────────────────────────

def check_transcript(rep: Report, course: dict, ch: str, manifest: dict):
    """전사가 무너진 챕터의 notes/docs 는 근거 없는 추론 산출물이다 → FAIL."""
    path = Path(course["paths"]["build"]) / ch / "transcript.txt"
    if not path.exists():
        return  # 분량 검사에서 REVIEW 처리
    video = manifest.get("video", {})
    # 나레이션 없는 구간(transcript.ignore_ranges)은 분자(전사)에서도 분모(길이)에서도
    # 빼야 한다 — 한쪽만 빼면 밀도가 무너져 멀쩡한 챕터가 FAIL 로 찍힌다.
    ranges = ignore_ranges(course)
    dur_min = effective_span(video.get("t_start", 0), video.get("t_end", 0), ranges) / 60
    if dur_min <= 0:
        return
    m = transcript_metrics(drop_ignored(parse_transcript(path), ranges), dur_min)
    violations = transcript_violations(m, course["verify"])
    if violations:
        rep.fail("전사품질",
                 f"{ch} 전사 불량 ({'; '.join(violations)}) — 이 전사 기반 "
                 "notes/docs 는 신뢰 불가, 재전사 후 재생성 필요")
    else:
        rep.info("전사품질",
                 f"밀도 {m['density']:.0f}자/분, 고유율 {m['uniqueness']:.2f}, "
                 f"최빈줄 점유율 {m['top_share']:.2f}")


# ── 검사 6: 분량 / 커버리지 ─────────────────────────────────────────────

def check_volume(rep: Report, course: dict, ch: str, manifest: dict, header_ts: list[int]):
    lo, hi = course["verify"]["notes_ratio"]
    bucket_min = course["verify"]["coverage_bucket_min"]

    # 마크업(앵커·링크·출처 주석·이미지 줄) 제외 본문 기준. talk 는 화면 원문도 뺀다
    # (코드 펜스 + 출처 프레임 OCR 과 겹치는 목록·표·인용 줄 — l2m.screen_verbatim_lines).
    nr = notes_ratio(course, ch)
    if nr is not None:
        ratio = nr["ratio"]
        screen = f"·화면 원문 {nr['screen_chars']}자" if nr.get("screen_chars") else ""
        rep.info("분량", f"notes_ratio = {ratio:.2f} (기준 {lo}~{hi}, 본문 기준 — "
                         f"마크업 {nr['markup_chars']}자{screen} 제외)")
        if ratio < lo:
            rep.review("분량", f"notes_ratio {ratio:.2f} < {lo} — 요약으로 퇴화 의심")
        elif ratio > hi:
            rep.review("분량", f"notes_ratio {ratio:.2f} > {hi} — 중복/장황 의심")
    else:
        rep.review("분량", "notes.md 또는 transcript.txt 없음 — 비율 검사 불가")

    video = manifest.get("video", {})
    t0, t1 = video.get("t_start", 0), video.get("t_end", 0)
    if t1 > t0 and header_ts:
        ranges = ignore_ranges(course)
        n_buckets = max(1, (t1 - t0 + BUCKET_SEC - 1) // BUCKET_SEC)
        covered = {(t - t0) // BUCKET_SEC for t in header_ts if t0 <= t < t1}
        # 나레이션 없는 구간뿐인 버킷은 앵커가 없는 것이 정상 — 기대에서 뺀다.
        expected = {b for b in range(n_buckets)
                    if effective_span(t0 + b * BUCKET_SEC,
                                      min(t0 + (b + 1) * BUCKET_SEC, t1), ranges) > 0}
        n_buckets = max(1, len(expected))
        covered &= expected
        need = min(bucket_min, n_buckets)
        rep.info("분량", f"커버리지: {len(covered)}/{n_buckets} 버킷 (10분 단위, 최소 {need})")
        if len(covered) < need:
            rep.review("분량", f"커버리지 버킷 {len(covered)} < {need} — 구간 누락 의심")
        gaps = sorted(expected - covered)
        if len(gaps) > n_buckets // 3:
            rep.review("분량", f"앵커 없는 버킷 {len(gaps)}개: {gaps[:10]}")


# ── 검사 7: 프레임 활용 ─────────────────────────────────────────────────

IMG_LINK_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")


def check_frames(rep: Report, course: dict, ch: str, files: list[Path], manifest: dict):
    """캡처 프레임이 있는데 문서에 이미지가 하나도 없으면 시각 자료 누락 의심."""
    # footage = 화면 고유 텍스트가 없는 영상 장면(말하는 사람·b롤). 문서에 실을
    # 시각 자료가 아니므로 "프레임은 있는데 이미지가 0개" 의 근거가 되지 못한다.
    frames = [f for f in (manifest.get("frames") or []) if f.get("kind") != "footage"]
    policy = course["output"].get("frame_images", "diagrams")
    if not frames or policy == "none" or not files:
        return
    n_img = sum(
        len(IMG_LINK_RE.findall(f.read_text(encoding="utf-8"))) for f in files
    )
    if n_img == 0:
        rep.review("프레임활용",
                   f"캡처 프레임 {len(frames)}개가 있으나 문서 이미지 0개 — "
                   f"다이어그램·도표·정리 슬라이드와 시연 과정·결과 화면 프레임 포함 검토 "
                   f"(output.frame_images={policy})")
    else:
        rep.info("프레임활용", f"문서 이미지 {n_img}개 (프레임 {len(frames)}개 중 선별)")


# ── 검사 7b: 문체 (style.register) ──────────────────────────────────────
# 문서가 하는 말만 센다 — 코드 블록·헤더·표·인용 블록·이미지·네비·숨김 주석 줄,
# 발언자 표기 줄(**이름**: …)은 남의 말이거나 명사형이라 세지 않는다
# (규칙: skills/lecture2md/references/style.md).
REG_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
REG_SKIP_RE = re.compile(
    r"^\s*(?:#{1,6}\s|\||>|!\[|<|\[(?:◀|▶|목차|//\]:)|\*\*[^*]+\*\*\s*:)")
REG_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
REG_QUOTE_RE = re.compile(r"“[^”]*”|\"[^\"\n]*\"|「[^」]*」|『[^』]*』|`[^`\n]*`")
REG_END_RE = re.compile(r"([가-힣]+)[.!?](?=\s|$)")
REG_MIN_WRONG = 3        # 이보다 적으면 우연(인용 부호 없는 인용 등)으로 본다
REG_MIN_SHARE = 0.05     # 다른 문체 어미가 분류된 문장의 이 비율 이상일 때만 REVIEW


def sentence_register(word: str) -> str | None:
    """문장 끝 어절 → polite(합니다체·해요체) / plain(한다체) / None(명사형 등 판단 밖).

    `-니다` 는 앞 글자에 ㅂ 받침이 있을 때만 합니다체다(합·습·입니다). "아니다" 를
    존댓말로 세던 오분류를 실측 14개 문서에서 걸러 낸 규칙이다.
    """
    if word.endswith(("니다", "니까")):
        if len(word) >= 3 and (ord(word[-3]) - 0xAC00) % 28 == 17:
            return "polite"
        return "plain" if word.endswith("다") else None
    if word.endswith("요"):
        return "polite"
    if word.endswith("다"):
        return "plain"
    return None


def register_sentences(text: str) -> list[tuple[int, str, str]]:
    """(줄 번호, polite|plain, 어절) — 코드·인용·헤더·표 밖 문장 어미."""
    out, fence = [], False
    for no, ln in enumerate(text.splitlines(), 1):
        if REG_FENCE_RE.match(ln):
            fence = not fence
            continue
        if fence or not ln.strip() or REG_SKIP_RE.match(ln):
            continue
        body = REG_QUOTE_RE.sub(" ", REG_LIST_RE.sub("", ln))
        for m in REG_END_RE.finditer(body):
            reg = sentence_register(m.group(1))
            if reg:
                out.append((no, reg, m.group(1)))
    return out


def check_register(rep: Report, course: dict, ch: str, files: list[Path]):
    """style.register 와 다른 문장 어미가 섞였으면 REVIEW (비율 휴리스틱 — FAIL 아님)."""
    want = course.get("style", {}).get("register", "polite")
    name = {"polite": "합니다체", "plain": "한다체"}
    total, wrong = 0, []
    for f in files:
        for no, reg, word in register_sentences(f.read_text(encoding="utf-8")):
            total += 1
            if reg != want:
                wrong.append(f"{f.name}:{no} '{word}'")
    if not total:
        return
    if len(wrong) >= REG_MIN_WRONG and len(wrong) / total >= REG_MIN_SHARE:
        rep.review("문체",
                   f"style.register={want}({name[want]}) 인데 다른 문체 어미 "
                   f"{len(wrong)}/{total}문장 — 예: {', '.join(wrong[:5])} "
                   f"(규칙: references/style.md · 고칠 몫: merge)")
    else:
        rep.info("문체", f"{name[want]} {total - len(wrong)}/{total}문장")


# ── 검사 8: 시크릿 ──────────────────────────────────────────────────────

def check_secrets(rep: Report, course: dict, ch: str, files: list[Path]):
    build = Path(course["paths"]["build"])
    targets = list(files)
    for pat in ("*.md", "*.ipynb", "*.txt", "*.json"):
        targets += (build / ch).rglob(pat)
    for f in targets:
        if "frames" in f.parts or f.name == "transcript.txt":
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for name, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                value = m.group(1) if m.groups() else m.group(0)
                if PLACEHOLDER_RE.search(value):
                    continue
                rep.fail("시크릿", f"{f}: {name} 패턴 검출 — 유출 확인 필요")
                break  # 파일당 패턴당 1회 보고


# ── 검사 9: 하드 랩 ─────────────────────────────────────────────────────

FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
# 이 표지로 시작하는 줄은 구조(헤더·리스트·표·주석·이미지·링크·HTML)이지
# 문단 이어쓰기가 아니다.
BLOCK_MARKER_RE = re.compile(
    r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|\||<!--|!\[|\[|<[A-Za-z/]|\$\$|-{3,}$|={3,}$)")
MATH_FENCE = "$$"
QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")


def _unquote(cur: str, prev: str) -> tuple[str, str]:
    """양쪽 다 인용 블록이면 `>` 를 한 겹씩 벗긴다 — 인용 안에서도 같은 규칙."""
    while True:
        mc, mp = QUOTE_RE.match(cur), QUOTE_RE.match(prev)
        if not (mc and mp):
            return cur, prev
        cur, prev = mc.group(1), mp.group(1)


def is_wrapped(cur: str, prev: str) -> bool:
    """cur 가 prev 문단의 이어쓰기(하드 랩)인가."""
    if not cur.strip() or not prev.strip():
        return False                      # 문단 경계
    cur, prev = _unquote(cur, prev)
    if not cur.strip() or not prev.strip():
        return False                      # 인용 블록 안의 문단 경계
    if BLOCK_MARKER_RE.match(cur) or QUOTE_RE.match(cur):
        return False                      # 구조 줄
    if (prev.lstrip().startswith(("#", "<!--", "![", "|", "[", "<", "$$"))
            or prev.rstrip().endswith(("-->", "$$"))):
        return False                      # 단독 블록(헤더·주석·이미지·표·링크·수식) 다음 줄
    return True


def wrapped_lines(text: str) -> list[tuple[int, str]]:
    """문단 중간에서 끊긴 줄(하드 랩)을 찾는다.

    markdown 문단은 빈 줄로만 나뉜다 — 빈 줄 없이 이어진 산문 줄은 전부
    임의 줄바꿈이다. 리스트 항목의 hanging indent 이어쓰기도 같은 위반.
    """
    lines = text.splitlines()
    fence = math = False
    hits: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        if FENCE_RE.match(line):
            fence = not fence
            continue
        if line.strip() == MATH_FENCE:      # 여러 줄 $$ … $$ 블록
            math = not math
            continue
        if fence or math or i == 0 or FENCE_RE.match(lines[i - 1]):
            continue
        if is_wrapped(line, lines[i - 1]):
            hits.append((i + 1, line.strip()))
    return hits


def check_wrap(rep: Report, course: dict, ch: str, files: list[Path]):
    """한 문단 = 한 줄 계약 (SKILL.md §마크다운 서식)."""
    total = 0
    for f in files:
        hits = wrapped_lines(f.read_text(encoding="utf-8"))
        if not hits:
            continue
        total += len(hits)
        ln, sample = hits[0]
        rep.fail("하드랩",
                 f"{f.name}: 문단 중간 줄바꿈 {len(hits)}줄 "
                 f"(첫 지점 {ln}행 \u2192 {sample[:36]}…) — "
                 f"한 문단/한 리스트 항목을 한 줄로 이어 쓸 것")
    if files and not total:
        rep.info("하드랩", "문단 중간 줄바꿈 없음")


# ── 검사 9b: 원시 HTML / 숨김 주석 ─────────────────────────────────────
#
# docs 는 HTML 을 끈 뷰어(markdown-it `html: False` 등)에서도 읽힌다. 거기서 원시
# HTML 은 `&lt;a id=…&gt;` 처럼 글자로 노출된다 — 헤더 끝 기계 앵커 주석이면 헤더
# 안에서. 기계용 정보는 숨김 주석 `[//]: # (…)` 로, 문서 안 링크는 헤더 자동 앵커로.
# 허용 태그는 course.yaml `verify.allow_html_tags` (기본 없음 — 허용해도 HTML 을 끈
# 뷰어에서는 노출된다).

def check_raw_html(rep: Report, course: dict, ch: str, files: list[Path]):
    index = Path(course["paths"]["docs"]) / "index.md"
    allow = frozenset(course["verify"].get("allow_html_tags") or [])
    total = 0
    for f in [*files, *([index] if index.exists() else [])]:
        text = f.read_text(encoding="utf-8")
        hits = raw_html(text, allow)
        if hits:
            total += len(hits)
            sample = ", ".join(f"{h['line']}행 {h['html'][:32]}" for h in hits[:3])
            rep.fail("원시HTML",
                     f"{f.name}: 원시 HTML {len(hits)}개 ({sample}{' …' if len(hits) > 3 else ''})"
                     f" — HTML 을 끈 뷰어에서 글자로 노출된다. 기계용 정보는 [//]: # (…), "
                     f"문서 안 링크는 헤더 자동 앵커로 (기존 문서: `l2m.py migrate-html`)")
        for prob in hidden_note_problems(text):
            rep.fail("숨김주석", f"{f.name}:{prob['line']}: {prob['msg']}")
    if files and not total:
        rep.info("원시HTML", "원시 HTML 없음" +
                 (f" (허용 태그: {', '.join(sorted(allow))})" if allow else ""))


# ── 검사 10: 실습 자료 완성·통합 ────────────────────────────────────────

def check_filled(rep: Report, course: dict, ch: str, files: list[Path], ws: Path):
    """fill 자료는 영상 근거로 채워져(§8.4) docs **본문**에 들어가야 한다.

    fill 여부는 선언이 아니라 **유효 role** 이다 — `role: reference` 로 선언된
    노트북이라도 빈칸 셀이 검출되면 fill 이다(l2m.resolve_materials). 선언만
    믿으면 "완성본"이라 적어 둔 빈칸 노트북이 스킵되어 스텁이 문서로 흘러간다.

    빈칸 자료를 채우기만 하고 링크로 걸어 두면 문서는 여전히 OCR 로 복원한
    코드를 싣게 된다 — 완성 자료를 만든 의미가 사라지므로 FAIL 로 막는다.
    """
    fills = [m for m in resolve_materials(ws, course, ch, "fill") if m["chapter"] == ch]
    if not fills:
        return
    promoted = [m for m in fills if m["declared_role"] != "fill"]
    if promoted:
        rep.info("실습완성",
                 "reference 선언이지만 빈칸 검출로 fill 처리: " +
                 ", ".join(f"{Path(m['file']).name}({m['blanks']}셀)" for m in promoted))
    build = Path(course["paths"]["build"])
    filled = sorted((build / ch).glob("practice_filled*"))
    if not filled:
        rep.fail("실습완성",
                 f"fill 자료 {len(fills)}개가 있으나 practice_filled.* 없음 — "
                 f"/lecture2md:fill-materials {ch} 미실행 (빈칸 스텁이 문서로 흘러간다)")
        return
    # 채운 뒤에도 빈칸이 남았으면 채운 것이 아니다 — 원본과 같은 검출기로 확인
    for f in filled:
        if f.suffix.lower() not in (".ipynb", ".py"):
            continue
        try:
            residual = detect_blanks(f)
        except (OSError, ValueError) as e:
            rep.fail("실습완성", f"{f.name}: 읽기/파싱 실패 ({e}) — ipynb 구조 파손 의심")
            continue
        if residual["blanks"]:
            cells = ", ".join(f"cell.{i['cell']}({i['kind']})" for i in residual["items"][:8])
            rep.fail("실습완성",
                     f"{f.name}: 채운 뒤에도 빈칸 {residual['blanks']}개 잔존 — {cells}"
                     f"{' …' if residual['blanks'] > 8 else ''}")

    nfc = lambda s: unicodedata.normalize("NFC", s)  # noqa: E731 — macOS NFD 파일명 대비
    names = {nfc(Path(m["file"]).name) for m in fills}
    ingested = build / ch / "ingested"
    wanted = {f"{kind}-{Path(n).stem}.md" for n in names for kind in ("notebook", "code")}
    norm = [f for f in (ingested.glob("*.md") if ingested.exists() else [])
            if nfc(f.name) in wanted]
    if not norm:
        rep.fail("실습완성",
                 f"완성본의 정규화 md 없음 ({', '.join(sorted(names))}) — "
                 f"fill-materials 가 ingested/notebook-<stem>.md 를 내보내야 "
                 f"make-notes·merge 가 정본으로 소비한다")

    docs_srcs = set()
    for f in files:
        docs_srcs |= {nfc(s) for s in src_notes(f.read_text(encoding="utf-8"))}
    if not any(n in d for n in names for d in docs_srcs):
        rep.fail("실습완성",
                 f"완성된 실습 자료가 docs 본문에 통합되지 않음 "
                 f"({', '.join(sorted(names))}) — 링크만으로는 부족하다: "
                 f"코드 블록 + [//]: # (src: ...) 로 통합할 것")
    else:
        rep.info("실습완성", f"실습 자료 {len(names)}개 본문 통합 확인")

    check_filled_quality(rep, course, ch, files, ws, filled)


# ── 검사 10b: 채운 코드의 실행 가능성·근거 (§8.4 — "채웠다" 가 "지어냈다" 가 아니게) ──

VISIBLE_WARN_RE = re.compile(r"^\s*>\s*⚠")


def _visible_warning_near(text: str, cell: int, span: int = 10) -> bool:
    """docs 에서 `cell.N` provenance 주위 ±span 줄에 독자에게 보이는 `> ⚠` 줄이 있는가.

    숨김 주석·HTML 주석 속 ⚠ 는 렌더링되지 않으므로 세지 않는다.
    """
    lines = text.splitlines()
    pat = re.compile(rf"\bcell\.{cell}\b")

    def mentions(ln: str) -> bool:
        body = parse_hidden_note(ln)
        if body is not None:
            return body.startswith("src:") and bool(pat.search(body))
        return any(pat.search(m.group(1)) for m in LEGACY_SRC_RE.finditer(ln))

    for i, ln in enumerate(lines):
        if mentions(ln):
            for j in range(max(0, i - span), min(len(lines), i + span + 1)):
                if VISIBLE_WARN_RE.match(lines[j]):
                    return True
    return False


def check_filled_quality(rep: Report, course: dict, ch: str, files: list[Path], ws: Path,
                         filled: list[Path]):
    docs_text = "\n".join(f.read_text(encoding="utf-8") for f in files)
    # (1) 실행 가능성 — 커널 없이 가능한 최대치: 구문 + 미정의 이름
    for f in filled:
        if f.suffix.lower() != ".ipynb":
            continue
        try:
            cells = notebook_code_cells(f)
        except (OSError, ValueError):
            continue
        errs = syntax_errors([(i, s) for i, s, _ in cells])
        if errs:
            rep.fail("실습완성",
                     f"{f.name}: 구문 오류 {len(errs)}셀 — " +
                     ", ".join(f"cell.{e['cell']}({e['error']})" for e in errs[:5]))
        undef = undefined_names([s for _, s, _ in cells])
        if undef:
            rep.review("실습완성",
                       f"{f.name}: 노트북 어디에서도 정의되지 않은 이름 참조 — " +
                       ", ".join(f"cell.{u['cell']}:{','.join(u['names'][:4])}" for u in undef[:6]))
        rep_blank = detect_blanks(f)
        if rep_blank["suspects"]:
            rep.review("실습완성",
                       f"{f.name}: 채운 뒤에도 의심 셀 {len(rep_blank['suspects'])}개 "
                       "(미정의 이름·미사용 지역변수) — " +
                       ", ".join(f"cell.{s['cell']}({s['kind']}:{','.join(s.get('names', [])[:3])})"
                                 for s in rep_blank["suspects"][:6]))
        # (2) 맥락 작성·영상과 다름·no-video 셀은 독자에게 보이는 ⚠️ 가 있어야 한다
        hidden = []
        for i, src, c in cells:
            tags = ((c.get("metadata") or {}).get("tags") or [])
            flagged = NOTE_NO_VIDEO_RE.search(src) or DEVIATION_RE.search(src)
            if flagged and not _visible_warning_near(docs_text, i):
                hidden.append(i)
        if hidden:
            rep.review("실습완성",
                       f"{f.name}: 맥락 작성/영상과 다름 셀이 docs 에 가시 경고(`> ⚠️`) 없이 실림 — "
                       f"cell {hidden[:8]} (숨김 주석만으로는 독자가 알 수 없다)")
        # (3) 저장된 실행 출력이 docs 에 하나도 반영되지 않았는가
        outs = []
        for i, src, c in cells:
            for o in c.get("outputs") or []:
                tx = o.get("text") or (o.get("data") or {}).get("text/plain") or ""
                tx = "".join(tx) if isinstance(tx, list) else str(tx)
                if len(tx.strip()) >= 20:
                    outs.append((i, tx))
        if outs:
            nd = norm_text(docs_text)
            shown = sum(1 for _, tx in outs if norm_text(tx)[:40] in nd)
            if shown == 0 and "> 출력" not in docs_text and "출력:" not in docs_text:
                rep.review("실습완성",
                           f"{f.name}: 실행 출력 {len(outs)}셀이 있으나 docs 에 하나도 반영되지 않음 "
                           "(merge 규칙: 완성 코드 + 실행 결과)")

    # (4) 근거 감사 — 표식 없는 셀·근거 없는 문구가 '강사 구현' 으로 실리지 않았는가
    try:
        reports = fill_audit(ws, course, ch)
    except (OSError, ValueError) as e:
        rep.review("실습완성", f"fill-audit 실패 ({e})")
        return
    for r in reports:
        s = r.get("summary") or {}
        name = Path(r.get("filled") or r["original"]).name
        if s.get("error"):
            continue
        ev = s.get("by_evidence", {})
        rep.info("실습완성",
                 f"{name}: 채운 셀 {s['changed_cells']} — 근거 " +
                 ", ".join(f"{k} {v}" for k, v in ev.items()) +
                 (f", no-video {len(s['no_video_cells'])}" if s.get("no_video_cells") else ""))
        if s.get("unlabeled_cells"):
            rep.review("실습완성",
                       f"{name}: 근거 표식([화면]/[음성]/[자료]/NOTE 영상 미등장) 없는 셀 "
                       f"{len(s['unlabeled_cells'])}개 — cell {s['unlabeled_cells'][:10]}")
        if s.get("unmarked_literals"):
            bad = [(c["cell"], lit) for c in r["cells"] for lit in c["unmarked_literals"]]
            rep.review("실습완성",
                       f"{name}: 전사·OCR·원본 어디에도 없는 문자열 {len(bad)}개가 '⚠ 문구 추정' 표식 "
                       f"없이 실림 — " + "; ".join(f"cell.{c}: {lit[:30]!r}" for c, lit in bad[:5]))
        if s.get("screen_claims_unsupported"):
            bad = [(c["cell"], lit) for c in r["cells"] for lit in c["screen_claim_unsupported"]]
            rep.review("실습완성",
                       f"{name}: [화면] 근거로 표기했지만 OCR 에 없는 문구 {len(bad)}개 — " +
                       "; ".join(f"cell.{c}: {lit[:30]!r}" for c, lit in bad[:5]))


# ── 메인 ────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ch")
    ap.add_argument("--workspace", "-C")
    args = ap.parse_args()

    ws = find_workspace(args.workspace)
    course = load_course(ws)
    ch = args.ch
    build = Path(course["paths"]["build"])

    manifest_path = build / ch / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}

    rep = Report()
    if not manifest:
        rep.fail("계약", f"{manifest_path} 없음 — 전처리 미완료")
    files = ch_doc_files(course, ch)

    check_sources(rep, course)
    check_split(rep, course, ch, files, manifest)
    check_doc_title(rep, course, ch, files, manifest)
    header_ts = check_anchors(rep, course, ch, files, manifest) or []
    check_provenance(rep, course, ch, files)
    check_transcript(rep, course, ch, manifest)
    check_volume(rep, course, ch, manifest, header_ts)
    check_frames(rep, course, ch, files, manifest)
    check_register(rep, course, ch, files)
    check_secrets(rep, course, ch, files)
    check_wrap(rep, course, ch, files)
    check_raw_html(rep, course, ch, files)
    check_filled(rep, course, ch, files, ws)

    # ── 보고 ──
    logs = build / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    result = {
        "ch": ch,
        "when": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "exit": rep.exit_code,
        "items": rep.items,
    }
    (logs / f"verify-{ch}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    reviews = [i for i in rep.items if i["level"] == "REVIEW"]
    if reviews:
        with open(logs / f"review-{ch}.md", "a", encoding="utf-8") as fh:
            fh.write(f"\n## 결정론 검사 REVIEW — {result['when']}\n\n")
            for i in reviews:
                fh.write(f"- [{i['check']}] {i['msg']}\n")

    for i in rep.items:
        mark = {"FAIL": "✗", "REVIEW": "△", "INFO": "·"}[i["level"]]
        print(f"{mark} [{i['level']:6}] {i['check']}: {i['msg']}")
    verdict = {0: "PASS", 1: "REVIEW", 2: "FAIL"}[rep.exit_code]
    print(f"\n{ch}: {verdict} (exit {rep.exit_code}) — 상세: {logs / f'verify-{ch}.json'}")
    sys.exit(rep.exit_code)


if __name__ == "__main__":
    main()
