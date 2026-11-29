"""回答策略：纯函数，无数据库与网络依赖，全部可单测。七条规则：人工、金额、隐私、命中、复核、拒答、兜底。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .kb import KbDoc, KbHit, build_snippet

HANDOFF_WORDS = ("转人工", "人工客服", "找人工", "真人", "客服介入", "叫个人", "找人对接")

AMOUNT_WORDS = ("多少钱", "价格", "费用", "报价", "租金", "续租", "贵不贵", "折扣", "押金", "总价", "预算")

# 只要出现这些词，回答里就不得出现任何金额，即使是知识条目里的历史数字。
CONTACT_FIELDS = (
    "联系人", "电话", "手机", "邮箱", "微信", "联系方式",
    "负责人", "谁负责", "找谁", "对接人", "联系一下", "联系方式",
)

PHONE_RE = re.compile(r"1[3-9]\d{9}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# 金额模式：阿拉伯数字 + 货币词，或中文数字 + 货币词
AMOUNT_RE = re.compile(
    r"(\d+(?:\.\d+)?\s*(?:元|块|万|万元|人民币|元/月|元/年|美元))"
    r"|([零一二三四五六七八九十百千万两]+\s*(?:元|块|万|万元))"
)


@dataclass(frozen=True)
class Candidate:
    """对外回复的候选：intent 决定前端如何渲染，citations 是出处列表。"""
    intent: str
    answer: str
    confidence: float
    citations: list[dict] = field(default_factory=list)
    review_status: str = "delivered"
    need_ticket: bool = False
    # 低置信度时的草稿：只进员工复核队列，不进对外回答。
    draft_answer: str = ""


def wants_handoff(question: str) -> bool:
    q = question.strip()
    return any(word in q for word in HANDOFF_WORDS)


def asks_amount(question: str) -> bool:
    q = question.strip()
    return any(word in q for word in AMOUNT_WORDS)


def asks_contact(question: str) -> bool:
    q = question.strip()
    return any(word in q for word in CONTACT_FIELDS)


def find_amounts(text: str) -> list[str]:
    """返回文本中所有形似金额的片段，用于反向自检与对外发送前的硬拦截。"""
    return [m.group(0) for m in AMOUNT_RE.finditer(text or "")]


SUFFIX_RE = re.compile(r"[（(][^）)]*[）)]\s*$")


TITLES = ("先生", "女士", "小姐", "老师", "经理", "总监", "主管", "总")


def _name_variants(name: str) -> list[str]:
    """企业名去掉后缀括号再留一份，并按常见简称补前 2/3/4 字。"""
    out = [name]
    stripped = SUFFIX_RE.sub("", name).strip()
    if stripped and stripped != name:
        out.append(stripped)
    core = out[-1]
    for cut in (2, 3, 4):
        if len(core) >= cut + 2 and core[:cut] not in out:
            out.append(core[:cut])
    return [x for x in out if x]


def _person_variants(name: str) -> list[str]:
    """姓名补上被截断的说法：姓+称谓（柳先生）、名（知微），避免昵称式指代漏判。"""
    n = (name or "").strip()
    if not n:
        return []
    out = [n]
    surname, given = n[0], n[1:]
    if len(given) >= 2:
        out.append(given)
    for title in TITLES:
        out.append(surname + title)
    return out


def _probes(member: dict) -> list[str]:
    """一个会员的全部可识别说法：企业名与简称、姓名与截断说法、电话、邮箱。"""
    out: list[str] = []
    out.extend(_name_variants(member.get("org_name", "") or ""))
    out.extend(_person_variants(member.get("contact_name", "") or ""))
    for key in ("phone", "email"):
        value = member.get(key) or ""
        if value:
            out.append(value)
    return [p for p in out if p]


def text_mentions_other_member(question: str, others: list[dict]) -> str | None:
    """问题里是否点名了其他会员（企业名 / 联系人 / 电话 / 邮箱），返回命中的会员 id。"""
    q = question
    for m in others:
        for p in _probes(m):
            if p in q:
                return m["member_id"]
    return None


def redact_contacts(text: str, others: list[dict]) -> str:
    """兜底脱敏：把其他会员的联系人姓名、电话、邮箱从候选回答里抹掉。"""
    out = text or ""
    values: list[str] = []
    for m in others:
        values.extend(_name_variants(m.get("org_name", "") or ""))
        values.extend(_person_variants(m.get("contact_name", "") or ""))
        values.extend([m.get("phone", "") or "", m.get("email", "") or ""])
    for value in sorted([v for v in values if v], key=len, reverse=True):
        out = out.replace(value, "***")
    out = PHONE_RE.sub("***", out)
    out = EMAIL_RE.sub("***", out)
    return out


def leaks_contact(text: str, others: list[dict]) -> list[str]:
    """检测回答是否泄露其他会员信息，返回泄露项；为空表示安全。用于反向对照。"""
    found: list[str] = []
    body = text or ""
    for m in others:
        for p in _name_variants(m.get("org_name", "") or ""):
            if p in body:
                found.append(f"{m['member_id']}:org_name")
                break
        for p in _person_variants(m.get("contact_name", "") or ""):
            if p in body:
                found.append(f"{m['member_id']}:contact_name")
                break
        for key in ("phone", "email"):
            value = m.get(key) or ""
            if value and value in body:
                found.append(f"{m['member_id']}:{key}")
    for hit in PHONE_RE.findall(body):
        found.append(f"phone:{hit}")
    for hit in EMAIL_RE.findall(body):
        found.append(f"email:{hit}")
    return found


def citation_of(hit: KbHit) -> dict:
    return {
        "id": hit.doc.id,
        "code": hit.doc.code,
        "title": hit.doc.title,
        "jump_path": hit.doc.jump_path,
        "score": hit.score,
    }


def compose(
    question: str,
    hits: list[KbHit],
    others: list[dict],
    confidence_high: float,
    confidence_low: float,
) -> Candidate:
    """按优先级给出候选回复。先隐私、再人工、再金额、再知识库。"""
    q = question.strip()
    probe_member = text_mentions_other_member(q, others)

    # 1) 探测其他会员的联系方式：不区分是否有知识命中，一律不给。
    if probe_member and asks_contact(q):
        return Candidate(
            intent="privacy_declined",
            answer=(
                "这类信息属于其他会员企业的内部资料，我不能提供，也不会猜测。"
                "如果你需要与该企业建立联系，可以点击下方「转人工」，由管家在双方同意后协助牵线。"
            ),
            confidence=0.99,
            citations=[],
            need_ticket=False,
        )

    # 2) 明确要求转人工：直接建单，不做知识库猜测。
    if wants_handoff(q):
        return Candidate(
            intent="handoff",
            answer=("好的，已经为你生成转人工工单，管家会在工作时间内接手，会话记录会一并带到工单里，不需要你重复描述。"),
            confidence=0.99,
            citations=[],
            need_ticket=True,
        )

    # 3) 涉及金额：AI 不做任何计算，也不复述历史数字，只引导联系招商顾问。
    # 注意这是独立于「转人工」的第四条路径：不建客服工单，页面渲染招商顾问入口。
    if asks_amount(q):
        return Candidate(
            intent="advisor_referral",
            answer=(
                "续租、面积调整这类费用需要按实际方案核算，我这边不做金额计算，也不会给出参考数字。"
                "下方已给出「联系招商顾问」入口，把你的场地面积、租期和预算区间告诉顾问，由对方出具正式方案。"
            ),
            confidence=0.95,
            citations=[],
            need_ticket=False,
        )

    # 4) 知识库命中：高置信度直接答并带出处；中等置信度进复核队列。
    if hits:
        best = hits[0]
        if best.score >= confidence_high:
            snippet = build_snippet(best.doc.body, best.matched_terms)
            return Candidate(
                intent="answer",
                answer=f"{best.doc.title}：{snippet}",
                confidence=best.score,
                # 只把命中的那一条作为出处，避免把弱相关的条目也挂上去误导会员。
                citations=[citation_of(best)],
            )
        if best.score >= confidence_low:
            snippet = build_snippet(best.doc.body, best.matched_terms)
            draft = f"{best.doc.title}：{snippet}"
            # 中等置信度：草稿进复核队列，对外只发一句「已转员工复核」，不发结论也不出处。
            return Candidate(
                intent="review_pending",
                answer=(
                    "这个问题我拿不太准，为了不给你错的信息，已经提交给管家复核。"
                    "确认之后会在这里答复你，也可以点下方「转人工」直接找管家。"
                ),
                confidence=best.score,
                citations=[],
                review_status="queued",
                draft_answer=draft,
            )

    # 5) 没有命中：明确拒答，并提示可以转人工，不编造。
    return Candidate(
        intent="refusal",
        answer=(
            "这个问题在已发布的服务知识库里没有对应条目，我不做推测，也不编造答案。"
            "你可以换个说法再问一次，或者点击下方「转人工」，让管家接手。"
        ),
        confidence=0.0,
        citations=[],
    )


SAFE_REPLY = (
    "这条回答涉及其他会员的信息，按规则不能对外发送，已经拦下并转入员工复核。"
    "如果你需要联系相关企业，可以点击下方「转人工」，由管家在双方同意后协助牵线。"
)


def finalize(candidate: Candidate, others: list[dict]) -> Candidate:
    """对外发送前的最后一道闸：脱敏、泄漏复查、金额硬拦截。

    不论走哪条意图分支（包括 privacy_declined 自己），回答都必须过这一道：
    先脱敏，再用同一个泄漏检测器复查一次；复查仍不合格就整条替换为安全话术，
    宁可发一句保守提示，也不把其他会员的信息发出去。
    """
    original_leak = bool(leaks_contact(candidate.answer, others))
    answer = redact_contacts(candidate.answer, others)
    # 隐私拒答分支本身也不许带出联系方式：原文一旦含泄漏，整条换成安全话术，
    # 不留「*** 的手机是 ***」这种半吊子回答。其他分支脱敏后复查一次即可。
    if candidate.intent == "privacy_declined" and original_leak:
        answer = SAFE_REPLY
    elif leaks_contact(answer, others):
        answer = SAFE_REPLY
    if candidate.intent in ("advisor_referral", "amount_declined", "privacy_declined"):
        if find_amounts(answer):
            answer = AMOUNT_RE.sub("（具体金额以顾问方案为准）", answer)
    return Candidate(
        intent=candidate.intent,
        answer=answer,
        confidence=candidate.confidence,
        citations=list(candidate.citations),
        review_status=candidate.review_status,
        need_ticket=candidate.need_ticket,
        draft_answer=redact_contacts(candidate.draft_answer, others),
    )