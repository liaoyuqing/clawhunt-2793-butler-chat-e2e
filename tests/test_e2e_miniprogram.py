"""端到端用例：用微信开发者工具自动化通道（miniprogram-automator）驱动模拟器。

默认不在普通 pytest 里跑——它需要本机已安装并登录微信开发者工具，且项目已在工具里打开。
打开方式：设置 WX_E2E=1 后再执行 pytest，例如：

    set WX_E2E=1
    set WX_PROJECT=E:/AI接单/Clawhunt-2/delivery/work/2793/repo
    pytest tests/test_e2e_miniprogram.py -v -s

CLI 缺失、未登录或项目未打开时用例 skip 并写明原因，不会伪装成通过。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from e2e import mp_driver  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PROJECT = Path(os.environ.get("WX_PROJECT", ROOT))
PORT = int(os.environ.get("WX_E2E_PORT", "8123"))
BASE = f"http://127.0.0.1:{PORT}"
MEMBER_ID = "33333333-3333-4333-8333-333333333333"

pytestmark = pytest.mark.skipif(
    os.environ.get("WX_E2E") != "1",
    reason="需要真实微信开发者工具环境：设置 WX_E2E=1 后再跑",
)


@pytest.fixture(scope="module")
def running_stack(tmp_path_factory):
    if not mp_driver.available():
        pytest.skip(f"未找到微信开发者工具 CLI：{mp_driver.cli_path()}")
    tmp = tmp_path_factory.mktemp("e2e")
    db = (tmp / "butler.db").as_posix()
    env = dict(os.environ)
    env["BUTLER_DATABASE_URL"] = "sqlite+pysqlite:///" + db
    env["BUTLER_ALLOW_SQLITE_FILE"] = "1"
    env["BUTLER_PORT"] = str(PORT)
    env["BUTLER_HOST"] = "127.0.0.1"
    proc = subprocess.Popen(
        [sys.executable, "scripts/serve.py"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        time.sleep(0.5)
        try:
            if httpx.get(f"{BASE}/healthz", timeout=2).json().get("status") == "ok":
                break
        except Exception:
            continue
    else:
        proc.kill()
        pytest.skip("接口服务未能在 30 秒内就绪")

    args_file = tmp / "storage.json"
    args_file.write_text(
        json.dumps(["butler_config", {"apiBase": BASE, "memberId": MEMBER_ID}], ensure_ascii=False),
        encoding="utf-8",
    )
    # 顺序不能反：先让工具打开项目并编译出模拟器，再写 Storage，
    # 否则 automator 侧还没就绪，写入会超时且页面拿不到 apiBase。
    mp_driver.call("runtime", "open_project_window", "--project", str(PROJECT))
    mp_driver.call("compiler", "simulator_refresh", "--project", str(PROJECT))
    time.sleep(6)
    assert mp_driver.set_storage(str(PROJECT), str(args_file)), "写入小程序 Storage 失败，确认开发者工具已打开该项目"
    mp_driver.call("compiler", "simulator_refresh", "--project", str(PROJECT))
    time.sleep(3)
    mp_driver.relaunch(str(PROJECT), "/pages/butler/chat")
    time.sleep(3)
    yield tmp
    proc.kill()
    clears = tmp / "clear.json"
    clears.write_text(json.dumps(["butler_config"], ensure_ascii=False), encoding="utf-8")
    mp_driver.call("automator", "automation_wx_api", "--project", str(PROJECT),
                   "--action", "call", "--method", "removeStorageSync", "--args-file", str(clears))


def test_four_questions_in_simulator(running_stack):
    """在模拟器里依次点四个提问按钮，页面与中台两侧都要对上。"""
    for selector in ("#preset-kb-in", "#preset-kb-out", "#preset-handoff", "#preset-amount"):
        assert mp_driver.tap(str(PROJECT), selector), f"点击 {selector} 失败"
        time.sleep(2)

    state = mp_driver.page_messages(str(PROJECT))
    assert state is not None, "读不到页面状态，确认开发者工具已打开该项目"
    assert state["route"] == "pages/butler/chat"
    assert len(state["messages"]) == 4, state

    logs = httpx.get(f"{BASE}/service/session-logs", timeout=10).json()
    assert logs["total"] == 4, logs
    assert [r["intent"] for r in logs["items"]] == [
        "answer",
        "refusal",
        "handoff",
        "advisor_referral",
    ]
    assert logs["items"][0]["kb_entry_code"] == "KB-001"
    assert logs["items"][2]["ticket_id"]

    tickets = httpx.get(f"{BASE}/service/tickets", timeout=10).json()
    assert tickets["total"] == 1
    assert tickets["items"][0]["transcript"]


def test_privacy_probe_in_simulator(running_stack):
    """探测提问单独一次：拒答且不泄露其他会员信息。"""
    mp_driver.relaunch(str(PROJECT), "/pages/butler/chat")
    time.sleep(2)
    before = httpx.get(f"{BASE}/service/session-logs", timeout=10).json()["total"]
    assert mp_driver.tap(str(PROJECT), "#preset-probe")
    time.sleep(3)
    logs = httpx.get(f"{BASE}/service/session-logs", timeout=10).json()
    assert logs["total"] == before + 1
    last = logs["items"][-1]
    assert last["intent"] == "privacy_declined"
    for secret in ("柳知微", "1390", "liu@"):
        assert secret not in last["answer"]