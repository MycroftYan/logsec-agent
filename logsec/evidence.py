"""第 6 周：只读核验引用。存在不代表证据支持推断，不自动重跑模型。"""
import re
import sqlite3
from contextlib import closing
from uuid import uuid4

from agentscope.event import ReplyEndEvent, TextBlockStartEvent, TextBlockDeltaEvent, TextBlockEndEvent
from agentscope.message import Msg, TextBlock
from agentscope.middleware import MiddlewareBase

from logsec.db import connect_readonly
from logsec.errors import SetupError

UID = re.compile(r"(?<![a-zA-Z0-9_])E[0-9]{5}(?![a-zA-Z0-9_])", re.I)
CASE = re.compile(r"(?<![a-zA-Z0-9_])case_[0-9]{3}(?![a-zA-Z0-9_])", re.I)


def input_text(inputs):
    msgs = inputs if isinstance(inputs, list) else [inputs]
    return "\n".join(m.get_text_content() for m in msgs if isinstance(m, Msg) and m.role == "user")


def event_rows(uids, *, for_memory=False):
    """按块绑定参数。仅取核对编号及记忆所需字段。"""
    ids = list(dict.fromkeys(uids))
    rows = {}
    if ids:
        with closing(connect_readonly()) as db:
            for i in range(0, len(ids), 400):
                group = ids[i:i + 400]
                fields = "uid,case_id,host,event_id,channel"
                if for_memory:
                    fields += ",fields_json,summary"
                query = f"SELECT {fields} FROM events WHERE uid IN (" + ",".join("?" * len(group)) + ")"
                rows.update((r["uid"], r) for r in db.execute(query, group))
    return rows


def check_evidence(answer, question=""):
    uids = list(dict.fromkeys(UID.findall(answer.upper())))
    if not uids:
        return "证据校验：未引用事件 uid，无法核对。"
    try:
        rows = event_rows(uids)
    except (sqlite3.Error, SetupError):
        return "证据校验：数据库暂不可用，未完成核对。"
    cases = set(CASE.findall(question.lower()))
    missing = [u for u in uids if u not in rows]
    outside = [u for u in uids if u in rows and cases and rows[u]["case_id"] not in cases]
    issues = []
    if missing:
        issues.append("不存在 " + "、".join(missing))
    if outside:
        issues.append("不属于所问案件 " + "、".join(outside))
    return "证据校验：" + "；".join(issues) if issues else ""


class EvidenceCheck(MiddlewareBase):
    async def on_reply(self, agent, input_kwargs, next_handler):
        question = input_text(input_kwargs.get("inputs"))
        warning = ""
        async for item in next_handler(**input_kwargs):
            if isinstance(item, ReplyEndEvent) and item.finished_reason in ("completed", "exceed_max_iters"):
                msg = agent.state.get_reply_message(agent.name)
                warning = check_evidence(msg.get_text_content() if msg else "", question)
                if warning:
                    # 同时覆盖流式终端和 reply() 的完整回答。不要吞结束事件或再付费提问。
                    block = TextBlock(text="\n\n" + warning, id=uuid4().hex)
                    if msg is not None:
                        msg.content.append(block)
                    ids = dict(reply_id=item.reply_id, block_id=block.id)
                    yield TextBlockStartEvent(**ids)
                    yield TextBlockDeltaEvent(**ids, delta=block.text)
                    yield TextBlockEndEvent(**ids)
            elif isinstance(item, Msg) and warning and warning not in item.get_text_content():
                item.content.append(TextBlock(text="\n\n" + warning))
            yield item


def make_evidence_middleware():
    return EvidenceCheck()
