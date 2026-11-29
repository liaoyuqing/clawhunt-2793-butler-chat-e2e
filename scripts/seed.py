"""种子数据：10 条虚构知识条目 + 3 名虚构会员（其中 1 名是本单的已认证会员）。

内容与 data/kb_seed.json 一致，便于单独核对；脚本幂等，重复执行不会产生重复行。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import get_engine, session_scope  # noqa: E402
from app.models import Base, KnowledgeEntry, Member  # noqa: E402
from app.settings import get_settings  # noqa: E402

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "kb_seed.json"


def seed() -> dict:
    settings = get_settings()
    Base.metadata.create_all(get_engine())
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    created = {"kb": 0, "members": 0}
    with session_scope() as s:
        for entry in payload["entries"]:
            exists = s.scalar(
                select(KnowledgeEntry).where(
                    KnowledgeEntry.org_id == settings.org_id,
                    KnowledgeEntry.code == entry["code"],
                )
            )
            if exists is not None:
                continue
            s.add(
                KnowledgeEntry(
                    org_id=settings.org_id,
                    site_id=settings.site_id,
                    created_by="seed",
                    code=entry["code"],
                    title=entry["title"],
                    body=entry["body"],
                    jump_path=entry["jump_path"],
                    keywords=",".join(entry["keywords"]),
                    status="published",
                )
            )
            created["kb"] += 1
        for m in payload["members"]:
            exists = s.scalar(select(Member).where(Member.id == m["member_id"]))
            if exists is not None:
                continue
            s.add(
                Member(
                    id=m["member_id"],
                    org_id=settings.org_id,
                    site_id=settings.site_id,
                    created_by="seed",
                    org_name=m["org_name"],
                    contact_name=m["contact_name"],
                    phone=m["phone"],
                    email=m["email"],
                    status="certified",
                )
            )
            created["members"] += 1
    return created


if __name__ == "__main__":
    result = seed()
    print(f"seeded kb={result['kb']} members={result['members']}")
