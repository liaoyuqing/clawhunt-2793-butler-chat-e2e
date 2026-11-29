"""数据库会话：一次性事务，正常提交、异常整体回滚。

连接串只来自环境变量 BUTLER_DATABASE_URL，本模块不提供任何默认值。
测试用内存库（夹具注入），端到端取证用文件型 SQLite，生产注入 PostgreSQL 16 连接串。
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base
from .settings import get_settings

_engine = None
_session_factory = None


def _build_engine(url: str):
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool, future=True)
    return create_engine(url, pool_pre_ping=True, future=True)


def get_engine():
    global _engine
    if _engine is None:
        _engine = _build_engine(get_settings().database_url)
        Base.metadata.create_all(_engine)
    return _engine


def get_session_factory():
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)
    return _session_factory


@contextmanager
def session_scope() -> Iterator[Session]:
    """一次性会话，正常提交、异常回滚。"""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def reset_state() -> None:
    """仅供测试：清空引擎缓存并重建表。"""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
    get_engine()
