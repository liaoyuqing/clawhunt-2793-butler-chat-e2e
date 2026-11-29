"""微信开发者工具自动化命令行封装（miniprogram-automator 通道）。

pytest 侧的端到端用例通过本模块驱动模拟器：调用本机 wechatide CLI 的 automation_* 工具，
与手工在开发者工具里点按等价。CLI 不在、未登录或项目未打开时抛 WeChatCliUnavailable，
由用例自行 skip，不会把环境问题算成用例失败。
"""
from __future__ import annotations

import json
import os
import time
import shutil
import subprocess
from pathlib import Path

DEFAULT_CLI = "E:/微信web开发者工具/wechatide.cmd"


class WeChatCliUnavailable(RuntimeError):
    pass


def cli_path() -> str:
    return os.environ.get("WX_IDE_CLI", DEFAULT_CLI)


def available() -> bool:
    p = Path(cli_path())
    return p.exists() or shutil.which(cli_path()) is not None


def call(client: str, tool: str, *extra: str, timeout: int = 120) -> dict | None:
    """调用一次 wechatide 工具，返回解析后的 JSON（找不到 JSON 时返回 None）。"""
    if not available():
        raise WeChatCliUnavailable(f"找不到微信开发者工具 CLI：{cli_path()}")
    cmd = [cli_path(), "-c", client, tool, *[str(e) for e in extra]]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    # wechatide 把 JSON 打到 stdout、进度日志打到 stderr，两者顺序不定，
    # 因此用 raw_decode 只取第一个完整 JSON 对象，后面的日志文本一律忽略。
    for raw in (proc.stdout or "", (proc.stdout or "") + (proc.stderr or "")):
        idx = raw.find("{")
        if idx < 0:
            continue
        try:
            return json.JSONDecoder().raw_decode(raw[idx:])[0]
        except json.JSONDecodeError:
            continue
    return None


def tap(project: str, selector: str) -> bool:
    res = call("automator", "automation_element_action", "--project", project, "--action", "tap", "--selector", selector)
    return bool(res and res.get("ok"))


def evaluate(project: str, fn_source: str):
    res = call("automator", "automation_evaluate", "--project", project, "--fn-source", fn_source)
    node = res or {}
    for key in ("result", "result", "result"):
        if isinstance(node, dict) and key in node:
            node = node[key]
        else:
            return None
    return node


def set_storage(project: str, args_file: str, retries: int = 3) -> bool:
    """写小程序 Storage。

    刚打开项目时模拟器还没编译完，automator 侧会超时；重试并返回是否成功，
    由调用方断言，避免静默失败后页面拿不到 apiBase 而白跑一遍。
    """
    for _ in range(retries):
        res = call(
            "automator",
            "automation_wx_api",
            "--project",
            project,
            "--action",
            "call",
            "--method",
            "setStorageSync",
            "--args-file",
            args_file,
        )
        if res and res.get("ok"):
            return True
        time.sleep(4)
    return False


def relaunch(project: str, url: str) -> None:
    call("automator", "automation_navigate", "--project", project, "--action", "reLaunch", "--url", url, "--wait", "3")


def page_messages(project: str):
    fn = ("function(){ var p=getCurrentPages(); var cur=p[p.length-1];"
          " return { route: cur.route, sessionId: cur.data.sessionId, messages: cur.data.messages }; }")
    return evaluate(project, fn)