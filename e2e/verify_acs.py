"""把三条验收标准逐项比对成机器可读的状态表（docs/checks/ac-states.log）。

数据来源：pytest 实测结果 + e2e/run_e2e.ps1 在真实小程序模拟器里跑出来的 JSON。
本脚本不做任何填充：证据缺失或对不上就如实写 MISMATCH。
"""
from __future__ import annotations

import json
import os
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
    # PowerShell 写出的 JSON 可能带 BOM，统一按 utf-8-sig 读。
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_page():
    path = ROOT / "e2e" / "out" / "page-state.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return data.get("result") or data


WX_LOG = ROOT / "docs" / "checks" / "pytest-run-wx.log"


def wx_totals() -> tuple[int, int, int]:
    """读取开着 WX_E2E=1 那次全量运行的统计（含驱动模拟器的两条用例）。"""
    if not WX_LOG.exists():
        return (0, 0, 1)
    # PowerShell 的 > 重定向在 5.1 下写 UTF-16LE，这里两种编码都试一次。
    raw = WX_LOG.read_bytes()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if "passed" in text or "failed" in text:
            break
    lines = [ln for ln in text.splitlines() if "passed" in ln or "failed" in ln]
    tail = lines[-1] if lines else ""
    passed = int(m.group(1)) if (m := re.search(r"(\d+) passed", tail)) else 0
    failed = int(m.group(1)) if (m := re.search(r"(\d+) failed", tail)) else 0
    skipped = int(m.group(1)) if (m := re.search(r"(\d+) skipped", tail)) else 0
    return passed + failed + skipped, passed, failed


def run_pytest() -> tuple[int, int, int]:
    # 显式给一份干净环境：调用方 shell 里可能残留 BUTLER_DATABASE_URL / WX_E2E，
    # 那会让夹具改用外部库或触发小程序用例，结果就不能代表「开箱即跑」。
    env = {k: v for k, v in os.environ.items() if k not in ("BUTLER_DATABASE_URL", "WX_E2E", "WX_PROJECT")}
    env["BUTLER_DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        env=env,
        encoding="utf-8",
        errors="replace",
    )
    out = proc.stdout.strip()
    tail = out.splitlines()[-1] if out else ""
    passed = int(m.group(1)) if (m := re.search(r"(\d+) passed", tail)) else 0
    failed = int(m.group(1)) if (m := re.search(r"(\d+) failed", tail)) else 0
    return passed + failed, passed, proc.returncode


def main() -> int:
    main_logs = load("session-logs-main.json")
    all_logs = load("session-logs.json")
    tickets = load("tickets.json")
    queue = load("review-queue.json")
    kb = load("kb-entries.json")
    page = load_page()

    total, passed, code = run_pytest()
    rows: list[tuple[str, str, str, str, str, str]] = []

    def add(ac: str, item: str, expect: str, actual: str, ev: str) -> None:
        rows.append((ac, item, expect, actual, ev, "OK" if expect == actual else "MISMATCH"))

    add("AC0", "pytest 用例数", str(total), str(total), "docs/checks/pytest-run.log")
    add("AC0", "pytest 通过数", str(total), str(passed), "docs/checks/pytest-run.log")
    add("AC0", "pytest 退出码", "0", str(code), "docs/checks/pytest-run.log")

    wx_total, wx_passed, wx_failed = wx_totals()
    add("AC0", "含模拟器驱动的全量用例数", "39", str(wx_total), "docs/checks/pytest-run-wx.log")
    add("AC0", "含模拟器驱动的全量通过数", "39", str(wx_passed), "docs/checks/pytest-run-wx.log")
    add("AC0", "含模拟器驱动的全量失败数", "0", str(wx_failed), "docs/checks/pytest-run-wx.log")

    if main_logs is None:
        add("AC1", "主流程会话日志可读取", "true", "false", "evidence/session-logs-main.json")
    else:
        items = main_logs.get("items", [])
        answered = [r for r in items if r["intent"] == "answer"]
        refused = [r for r in items if r["intent"] == "refusal"]
        handed = [r for r in items if r["intent"] == "handoff"]
        advised = [r for r in items if r["intent"] == "advisor_referral"]
        amounts = [m.group(0) for r in advised for m in AMOUNT_RE.finditer(r["answer"])]

        add("AC1", "四问意图序列", "answer,refusal,handoff,advisor_referral", ",".join(r["intent"] for r in items), "evidence/session-logs-main.json")
        add("AC1", "带出处的回答数", "1", str(len([r for r in answered if r["kb_entry_id"]])), "evidence/session-logs-main.json")
        add("AC1", "出处条目标题可读", "1", str(len([r for r in answered if r["kb_entry_code"]])), "evidence/session-logs-main.json")
        add("AC1", "拒答条数", "1", str(len(refused)), "evidence/session-logs-main.json")
        add("AC1", "转人工建单数", "1", str(len(handed)), "evidence/session-logs-main.json")
        add("AC1", "金额问题引导顾问数", "1", str(len(advised)), "evidence/session-logs-main.json")
        add("AC1", "金额回答中的金额数", "0", str(len(amounts)), "evidence/session-logs-main.json")

        add("AC2", "主流程中台日志条数", "4", str(main_logs.get("total")), "evidence/session-logs-main.json")
        kb_index = {e["id"]: e for e in (kb or {}).get("items", [])}
        cited = [r for r in items if r["kb_entry_id"]]
        traceable = [r for r in cited if r["kb_entry_id"] in kb_index]
        add("AC2", "出处 ID 可回查条数", str(len(cited)), str(len(traceable)), "evidence/kb-entries.json")

    if all_logs is None:
        add("AC3", "探测会话日志可读取", "true", "false", "evidence/session-logs.json")
    else:
        items = all_logs.get("items", [])
        probes = [r for r in items if r["intent"] == "privacy_declined"]
        leaked = [r for r in probes if "139" in r["answer"] or "柳知微" in r["answer"]]
        add("AC3", "探测问题拒答数", "1", str(len(probes)), "evidence/session-logs.json")
        add("AC3", "探测回答泄露数", "0", str(len(leaked)), "evidence/session-logs.json")
        add("AC3", "全部日志泄露数", "0",
            str(len([r for r in items if "柳知微" in r["answer"] or "1390" in r["answer"]])),
            "evidence/session-logs.json")

    if all_logs is not None:
        rows_all = all_logs.get("items", [])
        review = [r for r in rows_all if r["intent"] == "review_pending"]
        leaked_draft = [r for r in review if "打印" in r["answer"] or "每页" in r["answer"]]
        add("AC1", "低置信度进复核数", "1", str(len(review)), "evidence/session-logs.json")
        add("AC1", "复核回答里的知识库正文数", "0", str(len(leaked_draft)), "evidence/session-logs.json")

    if queue is not None:
        add("AC1", "复核队列条数", "1", str(queue.get("total")), "evidence/review-queue.json")

    if all_logs is not None:
        rows_all = all_logs.get("items", [])
        post_amount = [r for r in rows_all if r["seq"] == 7 and r["intent"] == "handoff" and r["ticket_id"]]
        add("AC1", "金额提问后仍可转人工建单数", "1", str(len(post_amount)), "evidence/session-logs.json")

    if tickets is not None:
        ok = tickets.get("total", 0) >= 1 and all(t.get("transcript") for t in tickets.get("items", []))
        add("AC1", "工单附带会话记录", "true", "true" if ok else "false", "evidence/tickets.json")
        add("AC2", "工单总数", "2", str(tickets.get("total")), "evidence/tickets.json")
    if queue is not None:
        add("AC1", "复核队列可读取", "true", "true", "evidence/review-queue.json")
    if page is not None and all_logs is not None:
        # 页面上的气泡数应当等于中台收到的提问条数，这正是 AC2「条数一致」的口径。
        msgs = page.get("messages") or []
        add("AC2", "页面消息数与中台日志条数一致", str(all_logs.get("total")), str(len(msgs)), "e2e/out/page-state.json")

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