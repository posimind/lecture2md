#!/usr/bin/env -S uv run --quiet
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""토큰·비용 실측 기록/보고 (§9 — 파일럿 실측 → 전체 강좌 비용 추정).

run_batch.sh 가 `claude -p --output-format json` 의 결과 파일을 record 로
넘기면 build/logs/costs.jsonl 에 누적하고, report 가 챕터×커맨드 비용 표와
미실측 챕터의 외삽 추정(챕터 길이 비례)을 출력한다.

대화형 세션에서 돌린 파일럿은 여기 잡히지 않는다 — 세션 안에서는 /cost 로
확인하거나, 파일럿도 `run_batch.sh ch1 ch1` 로 돌리면 자동 기록된다.

사용:
  cost_report.py record <result.json> --ch chN --cmd CMD [--model M]
                        [--text-log PATH]   # result 텍스트를 사람용 로그에 append
  cost_report.py report [--workspace PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from l2m import die, find_workspace, load_course  # noqa: E402

COMMANDS = ["ingest", "fill-materials", "make-notes", "merge", "verify"]


def costs_path(course: dict) -> Path:
    return Path(course["paths"]["build"]) / "logs" / "costs.jsonl"


def fmt_tok(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def fmt_dur(ms: int) -> str:
    s = ms // 1000
    return f"{s // 60}m{s % 60:02d}s" if s >= 60 else f"{s}s"


def do_record(course: dict, args) -> None:
    try:
        data = json.loads(Path(args.result).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        die(f"결과 json 파싱 실패: {args.result} ({e})")

    usage = data.get("usage") or {}
    entry = {
        "when": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ch": args.ch,
        "cmd": args.cmd,
        "model": args.model,
        "is_error": bool(data.get("is_error")),
        "num_turns": data.get("num_turns"),
        "duration_ms": data.get("duration_ms"),
        "total_cost_usd": data.get("total_cost_usd"),
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "cache_read_input_tokens": usage.get("cache_read_input_tokens", 0),
        "cache_creation_input_tokens": usage.get("cache_creation_input_tokens", 0),
    }
    path = costs_path(course)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    if args.text_log and isinstance(data.get("result"), str):
        with open(args.text_log, "a", encoding="utf-8") as fh:
            fh.write(f"\n── {entry['when']} {args.ch}/{args.cmd} ──\n")
            fh.write(data["result"].rstrip() + "\n")

    cost = entry["total_cost_usd"]
    print(
        f"[cost] {args.ch}/{args.cmd}: "
        f"{'$' + format(cost, '.3f') if cost is not None else '비용 미보고'} · "
        f"in {fmt_tok(entry['input_tokens'])}"
        f"(+cache r{fmt_tok(entry['cache_read_input_tokens'])}"
        f"/w{fmt_tok(entry['cache_creation_input_tokens'])}) "
        f"out {fmt_tok(entry['output_tokens'])} · "
        f"{entry['num_turns']}턴 · {fmt_dur(entry['duration_ms'] or 0)}"
    )


def load_records(course: dict) -> dict[tuple[str, str], dict]:
    """(ch, cmd) 별 최신 성공 기록. 재실행하면 이전 기록을 덮는다."""
    path = costs_path(course)
    latest: dict[tuple[str, str], dict] = {}
    if not path.exists():
        return latest
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not e.get("is_error"):
            latest[(e["ch"], e["cmd"])] = e
    return latest


def do_report(course: dict) -> None:
    records = load_records(course)
    if not records:
        die(f"기록 없음: {costs_path(course)} — run_batch.sh 실행 후 다시 시도하세요")

    chs = sorted({ch for ch, _ in records}, key=lambda c: int(c.lstrip("ch") or 0))
    cmds = [c for c in COMMANDS if any((ch, c) in records for ch in chs)]

    def cell(ch: str, cmd: str) -> str:
        e = records.get((ch, cmd))
        return f"${e['total_cost_usd']:.3f}" if e and e["total_cost_usd"] is not None else "—"

    w = 12
    print("챕터".ljust(6) + "".join(c.rjust(w) for c in cmds) + "합계".rjust(w))
    ch_totals = {}
    for ch in chs:
        total = sum(
            (records[(ch, c)]["total_cost_usd"] or 0)
            for c in cmds if (ch, c) in records
        )
        ch_totals[ch] = total
        print(ch.ljust(6) + "".join(cell(ch, c).rjust(w) for c in cmds)
              + f"${total:.3f}".rjust(w))
    grand = sum(ch_totals.values())
    print("합계".ljust(6) + " " * (w * len(cmds)) + f"${grand:.3f}".rjust(w))

    # 외삽: 실측 챕터의 $/분 → 미실측 챕터 길이에 비례 적용
    chapters_path = Path(course["paths"]["build"]) / "chapters.json"
    if not chapters_path.exists():
        return
    chapters = json.loads(chapters_path.read_text(encoding="utf-8"))["chapters"]
    dur = {c["id"]: (c["t_end"] - c["t_start"]) / 60 for c in chapters}
    measured = [c["id"] for c in chapters if c["id"] in ch_totals]
    remaining = [c["id"] for c in chapters if c["id"] not in ch_totals]
    m_min = sum(dur[c] for c in measured)
    if not remaining or m_min <= 0:
        return
    rate = sum(ch_totals[c] for c in measured) / m_min
    r_min = sum(dur[c] for c in remaining)
    print(f"\n실측 {len(measured)}개 챕터 ({m_min:.0f}분): ${rate:.4f}/분")
    print(f"미실측 {len(remaining)}개 챕터 ({r_min:.0f}분) 예상: ≈ ${rate * r_min:.2f}"
          f"  → 전체 강좌 예상 합계 ≈ ${grand + rate * r_min:.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", "-C")
    sub = ap.add_subparsers(dest="cmd_name", required=True)

    p = sub.add_parser("record")
    p.add_argument("result", help="claude -p --output-format json 결과 파일")
    p.add_argument("--ch", required=True)
    p.add_argument("--cmd", required=True)
    p.add_argument("--model", default=None)
    p.add_argument("--text-log", default=None)

    sub.add_parser("report")

    args = ap.parse_args()
    ws = find_workspace(args.workspace)
    course = load_course(ws)
    if args.cmd_name == "record":
        do_record(course, args)
    else:
        do_report(course)


if __name__ == "__main__":
    main()
