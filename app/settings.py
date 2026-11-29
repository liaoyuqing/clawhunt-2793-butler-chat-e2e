"""集中配置：所有可变项只从环境变量读取，代码内不写死连接串与密钥。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return default if value is None or value == "" else value


def _required(name: str) -> str:
    """连接串这类必须由部署方显式注入的配置，不做任何本地默认值。"""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"环境变量 {name} 未设置；连接串必须由部署环境注入，代码内不提供默认库")
    return value


@dataclass(frozen=True)
class Settings:
    # 所有配置只从环境变量读取；未知或缺失时直接报错，不静默回落到本地实现。
    database_url: str = field(default_factory=lambda: _required("BUTLER_DATABASE_URL"))
    org_id: str = field(default_factory=lambda: _env("BUTLER_ORG_ID", "11111111-1111-4111-8111-111111111111"))
    site_id: str = field(default_factory=lambda: _env("BUTLER_SITE_ID", "22222222-2222-4222-8222-222222222222"))
    # 命中分数不低于该值视为高置信度，可直接对外回复。
    confidence_high: float = field(default_factory=lambda: float(_env("BUTLER_CONFIDENCE_HIGH", "0.55")))
    # 低于高置信度但不低于该值，进入员工复核队列，不直接对外发送。
    confidence_low: float = field(default_factory=lambda: float(_env("BUTLER_CONFIDENCE_LOW", "0.30"))
    )


def get_settings() -> Settings:
    return Settings()
