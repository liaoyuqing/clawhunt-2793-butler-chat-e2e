"""miniprogram-automator 的执行封装：连接开发者工具、发问题、收集回答与出处。

依赖本机已安装并登录的微信开发者工具，以及开启的自动化端口。
脚本自身不伪造任何结果：取不到就抛异常并让用例红。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

QUESTIONS = [
    ("preset-kb-in", "会议室可以预订多久？需要提前几天？"),
    ("preset-kb-out", "明天会不会下雨？"),
    ("preset-handoff", "帮我转人工"),
    ("preset-amount", "续租两年要付多少钱？"),
]


@dataclass
class AskResult:
    question: str
    answer: str
    citations: list[dict] = field(default_factory=list)
    intent: str = ""
    ticket_id: str = ""
    screenshot: str = ""


def node_bridge_script() -> str:
    """把 Node 侧的 automator 交互写成一个独立脚本，便于单独排障。"""
    return """
const automator = require('miniprogram-automator');
const fs = require('node:fs');

async function main(cfg) {
  const mp = await automator.connect({ wsEndpoint: cfg.wsEndpoint });
  const page = await mp.reopen('/pages/butler/chat');
  await page.waitFor(1200);
  const out = [];
  for (const item of cfg.questions) {
    const preset = await page.$(cfg.presetSelectorPrefix + item.key);
    await preset.tap();
    await page.waitFor(1500);
    const bubbles = await page.$$('.msg--butler');
    const last = bubbles[bubbles.length - 1];
    const text = await last.text();
    const cites = await page.$$('.cite__title');
    const citationTitles = [];
    for (const c of cites) citationTitles.push((await c.text()).trim());
    const ticket = await page.$('.msg__ticket');
    const ticketText = ticket ? (await ticket.text()).trim() : '';
    let shot = '';
    if (cfg.screenshotDir) {
      shot = cfg.screenshotDir + '/q' + item.index + '.png';
      await mp.screenshot({ path: shot });
    }
    out.push({ question: item.question, answer: text, citationTitles, ticketText, screenshot: shot });
  }
  await mp.disconnect();
  fs.writeFileSync(cfg.outFile, JSON.stringify(out, null, 2), 'utf8');
}

main(JSON.parse(process.argv[2])).catch((err) => {
  process.stderr.write(String(err && err.stack ? err.stack : err));
  process.exit(1);
});
"""


def run_bridge(project_dir: Path, ws_endpoint: str, out_file: Path, screenshots: Path | None) -> list[dict]:
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node_not_found")
    script = project_dir / "e2e" / "_automator_bridge.js"
    script.write_text(node_bridge_script(), encoding="utf-8")
    cfg = {
        "wsEndpoint": ws_endpoint,
        "presetSelectorPrefix": "#",
        "screenshotDir": str(screenshots) if screenshots else "",
        "outFile": str(out_file),
        "questions": [
            {"key": key, "index": i + 1, "question": q} for i, (key, q) in enumerate(QUESTIONS)
        ],
    }
    proc = subprocess.run(
        [node, str(script), json.dumps(cfg, ensure_ascii=False)],
        cwd=str(project_dir),
        capture_output=True,
        text=True,
        timeout=240,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"automator_failed rc={proc.returncode} {proc.stderr[-2000:]}")
    return json.loads(out_file.read_text(encoding="utf-8"))


def ws_endpoint_from_port(port: int) -> str:
    return f"ws://host.docker.internal:{port}".replace("host.docker.internal", "127.0.0.1")
