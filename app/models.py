"""业务表。统一含 id(UUID) / org_id / site_id / created_at / created_by / updated_at / deleted_at。"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class CommonColumns:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)


class KnowledgeEntry(CommonColumns, Base):
    """知识条目（S3-KB 对接点：cid 即出处 ID）。"""
    __tablename__ = "kb_entry"

    code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    jump_path: Mapped[str] = mapped_column(String(300), nullable=False)
    keywords: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="published")

    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_kb_entry_org_code"),)


class Member(CommonColumns, Base):
    """会员企业。测试数据全部虚构。"""
    __tablename__ = "member"

    org_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(64), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    email: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="certified")


class ChatSession(CommonColumns, Base):
    """一次会话（小程序 pages/butler/chat 打开到关闭）。"""
    __tablename__ = "chat_session"

    member_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="miniprogram")


class ChatMessage(CommonColumns, Base):
    """中台会话日志的一行：会员、时间、问题、回答、出处 ID 全部落库。"""
    __tablename__ = "chat_message"

    session_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    member_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    # answer | refusal | handoff | advisor_referral | privacy_declined | review_pending
    intent: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="delivered")
    kb_entry_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kb_entry_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ticket_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    ask_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("session_id", "seq", name="uq_chat_message_session_seq"),)


class ServiceTicket(CommonColumns, Base):
    """转人工工单，中台 /service/tickets 读取。"""
    __tablename__ = "service_ticket"

    member_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    source_message_id: Mapped[str] = mapped_column(String(36), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    assignee: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ReviewQueueItem(CommonColumns, Base):
    """低置信度回答的员工复核队列：对外回复已生成但未发送。"""
    __tablename__ = "review_queue_item"

    message_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    member_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    draft_answer: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
