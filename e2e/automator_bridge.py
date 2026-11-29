"""pytest ↔ miniprogram-automator 桥：调用仓库内的 Node 脚本驱动真实模拟器。

这一层只做进程编排：起接口桩 → 调 e2e/automator_e2e.js（官方 Node 包
miniprogram-automator）→ 读回它写的 JSON 证据 → 判定。判定写在 pytest 里，
所以失败会以正常的用例失败形式出现，而不是藏在脚本内部。

前置条件（缺任一条则用例 skip 并写明原因，不伪装通过）：
  1. 本机装有 Node 18+；
  2. 仓库根已执行过 npm install（装 miniprogram-automator）；
  3. 微信开发者工具已登录并已执行
     cli.bat auto --project <repo 根> --auto-port 9420
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
NODE = os.environ.get("WX_NODE", "node")
WS = os.environ.get("WX_E2E_WS", "ws://127.0.0.1:9420")
PORT = int(os.environ.get("WX_E2E_PORT", "8124"))
BASE = f"http://127.0.0.1:{PORT}"


def node_ready() -> tuple[bool, str]:
    """检查 Node 与官方自动化包是否就位。"""
    if shutil.which(NODE) is None:
        return False, "未找到 node，可执行文件不在这台机器的 PATH 上"
    if not (ROOT / "node_modules" / "miniprogram-automator").exists():
        return False, "未安装 miniprogram-automator：在仓库根执行 npm install"
    return True, ""


def start_stub(tmp: Path) -> subprocess.Popen:
    env = dict(os.environ)
    env["BUTLER_DATABASE_URL"] = "sqlite+pysqlite:///" + (tmp / "butler.db").as_posix()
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
                return proc
        except Exception:
            continue
    proc.kill()
    raise RuntimeError("接口桩未能在 30 秒内就绪")


def run_automator(tmp: Path) -> dict:
    """跑一次完整闭环，返回脚本写出的检查清单与证据。"""
    env = dict(os.environ)
    env["E2E_API_BASE"] = BASE
    env["E2E_OUT"] = str(tmp)
    env["E2E_WS"] = WS
    proc = subprocess.run(
        [NODE, "e2e/automator_e2e.js"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    state_path = tmp / "automator-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    state["stdout"] = proc.stdout
    state["stderr"] = proc.stderr
    state["returncode"] = proc.returncode
    return state


def load(name: str, tmp: Path):
    path = tmp / name
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
