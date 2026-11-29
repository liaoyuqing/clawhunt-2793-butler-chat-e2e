"""端到端用例：pytest 驱动官方 miniprogram-automator 在真实模拟器里跑完整闭环。

默认不在普通 pytest 里跑——它需要本机已登录的微信开发者工具，以及已打开的自动化端口。
打开方式：

    set WX_E2E=1
    pytest tests/test_e2e_miniprogram.py -v -s

缺少 Node、缺少 miniprogram-automator、或自动化端口连不上时，用例 skip 并说明原因，
不会伪装成通过。真跑通过时的输出形如 35 passed。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
import pytest

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from e2e import automator_bridge as bridge  # noqa: E402

pytestmark = pytest.mark.skipif(
    os.environ.get("WX_E2E") != "1",
    reason="需要真实微信开发者工具环境：设置 WX_E2E=1 后再跑",
)


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    ok, why = bridge.node_ready()
    if not ok:
        pytest.skip(why)
    tmp = tmp_path_factory.mktemp("e2e")
    proc = bridge.start_stub(tmp)
    try:
        state = bridge.run_automator(tmp)
    finally:
        proc.kill()
    if state.get("returncode") == 2 and "connect" in (state.get("stderr") or ""):
        pytest.skip("连不上自动化端口，先执行 cli.bat auto --project <repo> --auto-port 9420")
    yield tmp, state


def test_four_questions_in_simulator(run):
    tmp, state = run
    assert state.get("returncode") == 0, state.get("stdout", "") + state.get("stderr", "")
    assert state.get("checks"), "自动化脚本没有产出检查项，说明模拟器没跑起来"
    failed = [c for c in state["checks"] if not c["ok"]]
    assert not failed, failed

    logs = bridge.load("session-logs-main.json", tmp)
    assert logs["total"] == 4
    assert [r["intent"] for r in logs["items"]] == [
        "answer",
        "refusal",
        "handoff",
        "advisor_referral",
    ]
    assert logs["items"][0]["kb_entry_code"] == "KB-001"
    assert logs["items"][2]["ticket_id"]
    assert not logs["items"][3]["ticket_id"], "金额问题不应建工单"

    tickets = bridge.load("tickets.json", tmp)
    assert tickets["total"] == 2
    assert all(t["transcript"] for t in tickets["items"])


def test_privacy_probe_in_simulator(run):
    tmp, _ = run
    logs = bridge.load("session-logs.json", tmp)
    probes = [r for r in logs["items"] if r["intent"] == "privacy_declined"]
    assert len(probes) == 1, logs["items"]
    answer = probes[0]["answer"]
    for secret in ("柳知微", "1390", "liu@"):
        assert secret not in answer
    # 会话日志条目用 kb_entry_id 记出处，探测回答必须没有出处。
    assert not probes[0]["kb_entry_id"]


def test_low_confidence_goes_to_review_queue(run):
    tmp, _ = run
    logs = bridge.load("session-logs.json", tmp)
    review = bridge.load("review-queue.json", tmp)
    pending = [r for r in logs["items"] if r["intent"] == "review_pending"]
    assert len(pending) == 1
    assert "打印" not in pending[0]["answer"], "复核中的知识库正文不能对外发送"
    assert review["total"] == 1
    assert review["items"][0]["status"] == "pending"


def test_session_log_count_matches_page(run):
    tmp, _ = run
    page = bridge.load("page-state.json", tmp)
    logs = bridge.load("session-logs.json", tmp)
    assert len(page["messages"]) == logs["total"]
