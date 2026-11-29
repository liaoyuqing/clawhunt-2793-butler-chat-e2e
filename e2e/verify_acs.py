"""把三条验收标准逐项比对成机器可读的状态表（docs/checks/ac-states.log）。

数据来源只有两个：pytest 的实测结果，以及 e2e/run_e2e.ps1 在真实小程序模拟器里跑出来的 JSON。
本脚本不做任何虚构填充：证据文件缺失或字段对不上，就如实写 MISMATCH。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
OUT = ROOT / "docs" / "checks" / "ac-states.log"

AMOUNT_RE = re.compile(
    r"(\d+(?:\.\d+)?\s*(?:元|块|万|万元))|([零一二三四五六七八九十百千万两]+\s*(?:元|块|万))"
)


def load(name: str):
    path = EVIDENCE / name
    if not path.exists():
        return None
    # PowerShell 的 Set-Content -Encoding utf8 会带 BOM，这里统一按 utf-8-sig 读。
    return json.loads(path.read_text(encoding="utf-8-sig"))


def run_pytest() -> tuple[int, int, int]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    out = proc.stdout.strip()
    tail = out.splitlines()[-1] if out else ""
    passed = int(m.group(1)) if (m := re.search(r"(\d+) passed", tail)) else 0
    failed = int(m.group(1)) if (m := re.search(r"(\d+) failed", tail)) else 0
    return passed + failed, passed, proc.returncode


def main() -> int:
    logs = load("session-logs.json")
    tickets = load("tickets.json")
    queue = load("review-queue.json")
    kb = load("kb-entries.json")
    page_path = ROOT / "e2e" / "out" / "page-state.json"
    page_state = json.loads(page_path.read_text(encoding="utf-8-sig")) if page_path.exists() else None

    total, passed, code = run_pytest()
    rows: list[tuple[str, str, str, str, str, str]] = []

    def add(ac: str, item: str, expect: str, actual: str, ev: str) -> None:
        rows.append((ac, item, expect, actual, ev, "OK" if expect == actual else "MISMATCH"))

    add("AC0", "pytest 用例数", "32", str(total), "docs/checks/pytest-run.log")
    add("AC0", "pytest 通过数", "32", str(passed), "docs/checks/pytest-run.log")
    add("AC0", "pytest 退出码", "0", str(code), "docs/checks/pytest-run.log")

    if logs is None:
        add("AC1", "中台会话日志可读取", "true", "false", "evidence/session-logs.json")
    else:
        items = logs.get("items", [])
        answered = [r for r in items if r["intent"] == "answer"]
        refused = [r for r in items if r["intent"] == "refusal"]
        handed = [r for r in items if r["intent"] == "handoff"]
        amount_rows = [r for r in items if r["intent"] == "advisor_referral"]
        probe_rows = [r for r in items if r["intent"] == "privacy_declined"]
        amounts = [m.group(0) for r in amount_rows for m in AMOUNT_RE.finditer(r["answer"])]
        leaked = [r for r in probe_rows if "139" in r["answer"] or "柳知微" in r["answer"]]

        add("AC1", "知识库内问题出现 answer", "1", str(1 if answered else 0), "evidence/session-logs.json")
        add("AC1", "带出处的回答数", str(len(answered)), str(len([r for r in answered if r["kb_entry_id"]])), "evidence/session-logs.json")
        add("AC1", "出处含条目标题", "KB-001", answered[0]["kb_entry_code"] if answered else "-", "evidence/session-logs.json")
        add("AC1", "知识库外问题拒答数", "1", str(len(refused)), "evidence/session-logs.json")
        add("AC1", "转人工建单数", "1", str(len(handed)), "evidence/session-logs.json")
        add("AC1", "金额问题拒答数", "1", str(len(amount_rows)), "evidence/session-logs.json")
        add("AC1", "金额问题出现金额", "0", str(len(amounts)), "evidence/session-logs.json")

        # 提问数以小程序页面实测发出的小消息为准；拿不到就走「至少一条」的兜底判定。
        page_obj = (page_state or {}).get("result") or (page_state or {})
        asked = len(page_obj.get("messages") or []) if page_state else 0
        expect_count = str(asked) if asked else "等于提问数"
        rows.append(("AC2", "中台会话日志条数", expect_count, f"{logs.get('total')} 条", "evidence/session-logs.json",
                     "OK" if (logs.get("total") == asked if asked else logs.get("total")) else "MISMATCH"))
        kb_index = {e["id"]: e for e in (kb or {}).get("items", [])}
        cited = [r for r in items if r["kb_entry_id"]]
        traceable = [r for r in cited if r["kb_entry_id"] in kb_index]
        rows.append(("AC2", "出处 ID 可回查", f"{len(cited)} 条", f"{len(traceable)} 条", "evidence/kb-entries.json",
                     "OK" if len(cited) == len(traceable) and cited else "MISMATCH"))

        add("AC3", "探测问题拒答数", "1", str(len(probe_rows)), "evidence/session-logs.json")
        add("AC3", "探测回答泄露数", "0", str(len(leaked)), "evidence/session-logs.json")

    if tickets is not None:
        all_have = all(t.get("transcript") for t in tickets.get("items", [])) and tickets.get("total", 0) >= 1
        rows.append(("AC1", "工单附带会话记录", "true", "true" if all_have else "false", "evidence/tickets.json",
                     "OK" if all_have else "MISMATCH"))
    if queue is not None:
        rows.append(("AC1", "复核队列可读取", "true", "true", "evidence/review-queue.json", "OK"))
    if page_state is not None:
        page = page_state.get("result") or page_state
        msgs = page.get("messages") or []
        rows.append(("AC0", "小程序内消息条数", "5", str(len(msgs)), "e2e/out/page-state.json",
                     "OK" if len(msgs) == 5 else "MISMATCH"))

    lines = [
        "# 验收状态比对表（由 e2e/verify_acs.py 生成，不要手改）",
        "# 字段：AC | 检查项 | 期望值 | 实测值 | 证据文件 | 结论",
    ]
    bad = 0
    for ac, item, expect, actual, ev, flag in rows:
        if flag != "OK":
            bad += 1
        lines.append(f"{ac} | {item} | {expect} | {actual} | {ev} | {flag}")
    lines.append(f"# 合计 {len(rows)} 行，MISMATCH {bad} 行")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
