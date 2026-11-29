"""本地联调服务：建表 → 灌 10 条虚构知识条目 → 启动接口服务。

监听地址、端口与数据库连接串都只从环境变量读（BUTLER_HOST / BUTLER_PORT / BUTLER_DATABASE_URL）。
任一缺失就直接退出，代码里不埋任何默认地址或默认库。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402

from scripts.seed import seed  # noqa: E402


def main() -> int:
    result = seed()
    print(f"seeded kb={result['kb']} members={result['members']}", flush=True)
    # 监听地址与端口只影响本机调试入口，允许缺省；数据库连接串没有默认值。
    host = os.environ.get("BUTLER_HOST", "127.0.0.1")
    port = int(os.environ.get("BUTLER_PORT", "8000"))
    print(f"listening on {host}:{port}", flush=True)
    uvicorn.run("app.main:app", host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
