"""测试夹具：每个用例一个干净的内存库 + 已发布 10 条知识条目 + 3 名虚构会员。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 夹具自己注入测试用连接串，不依赖外部环境，也不读服务进程的任何配置来源。
# 这里是测试进程内的内存库（用例结束即消失），不是服务默认值。
os.environ["BUTLER_DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ.setdefault("BUTLER_CONFIDENCE_HIGH", "0.55")
os.environ.setdefault("BUTLER_CONFIDENCE_LOW", "0.30")


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app import db as db_mod
    from app.main import app

    db_mod.reset_state()
    from scripts.seed import seed

    seed()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def seeded_members(client):
    return client.get("/members").json()["items"]
