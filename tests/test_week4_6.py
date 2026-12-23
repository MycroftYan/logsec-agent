"""D 的离线验收，所有新增笔记、轨迹都写进临时目录。"""
import asyncio
from types import SimpleNamespace

import pytest
from agentscope.event import ReplyEndEvent, TextBlockDeltaEvent
from agentscope.message import AssistantMsg, ToolResultBlock, TextBlock
from agentscope.middleware import AgenticMemoryMiddleware
from agentscope.permission import PermissionBehavior, PermissionMode

import config
from logsec.agent import build_agent
from logsec.context import ContextMonitor, make_context_config
from logsec.evidence import EvidenceCheck, check_evidence
from logsec.memory import CaseMemory, decode, normalize_entity, select_facts
from logsec.ui import export


@pytest.fixture
def sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    for name in ("ENABLE_CONTEXT_MANAGEMENT", "ENABLE_MEMORY", "ENABLE_EVIDENCE_CHECK", "ENABLE_FANCY_UI"):
        monkeypatch.setattr(config, name, True)
    return tmp_path


def test_switches(sandbox, monkeypatch):
    a = build_agent(api_key="test-only")
    assert isinstance(a.logsec_memory, AgenticMemoryMiddleware)
    assert isinstance(a.logsec_monitor, ContextMonitor)
    assert a.state.permission_context.mode == PermissionMode.ACCEPT_EDITS
    assert list(a.state.permission_context.working_directories) == [str(sandbox/"memory")]
    assert {x.name for x in a.logsec_memory.file_tools} == {"Read","Write","Edit"}
    assert any(isinstance(m, EvidenceCheck) for m in a._reply_middlewares)
    for name in ("ENABLE_CONTEXT_MANAGEMENT", "ENABLE_MEMORY", "ENABLE_EVIDENCE_CHECK"):
        monkeypatch.setattr(config, name, False)
    b = build_agent(api_key="test-only")
    assert b.logsec_memory is b.logsec_monitor is None
    assert not b._reply_middlewares and b.state.permission_context.mode == PermissionMode.DEFAULT


def test_real_truncation(sandbox):
    a = build_agent(api_key="test-only")
    cfg = make_context_config()
    assert 0 < cfg.reserve_ratio < cfg.trigger_ratio < 0.9
    # 与 2.0.12 的真实工具流程一致，模型收到的是文本块列表。
    original = "test log " * 3500
    tool = ToolResultBlock(id="id", name="test", output=[TextBlock(text=original)], state="success")
    kept, rest = asyncio.run(a._split_tool_result_for_compression(tool))
    assert rest is not None and kept.output
    assert 0 < len(kept.output[0].text) < len(original)
    assert kept.output[0].text + rest.output[0].text == original


def test_monitor_not_every_threshold_check():
    async def run():
        m = ContextMonitor()
        agent = SimpleNamespace(state=SimpleNamespace(context=[1,2,3], summary=None))
        async def noop():
            pass
        async def compress():
            agent.state.context = [3]
            agent.state.summary = "归纳"
        m.turn = 3
        await m.on_compress_context(agent, {}, noop)
        assert not m.history
        await m.on_compress_context(agent, {}, compress)
        assert m.history == [(3, "生成摘要")]
    asyncio.run(run())


@pytest.mark.parametrize("text,q,expected", [
    ("日志[E02100]，另见 E02104。", "case_010", ""),
    ("E02100 E99999 E99999","case_010","不存在 E99999"),
    ("E02100","case_004","不属于所问案件"),
    ("无引用","","未引用"),
    ("E999999","","未引用"),
    ("编号e02100。","",""),
    ("E02100 E02001","case_010 case_001",""),
])
def test_check(text, q, expected):
    result = check_evidence(text,q)
    assert (expected in result if expected else not result)
    assert result.count("E99999") <= 1


def test_evidence_stream_and_final_once():
    async def run():
        msg = AssistantMsg(name="LogSec",content="伪造的编号 [E99999]")
        a = SimpleNamespace(name="LogSec",state=SimpleNamespace(get_reply_message=lambda _:msg))
        async def reply():
            yield ReplyEndEvent(session_id="s",reply_id="r")
            yield msg.model_copy(deep=True)
        events = [x async for x in EvidenceCheck().on_reply(a,{},reply)]
        assert any(isinstance(x,TextBlockDeltaEvent) and "不存在" in x.delta for x in events)
        assert events[-1].get_text_content().count("证据校验") == 1
        assert isinstance(events[-2],ReplyEndEvent)
    asyncio.run(run())


@pytest.mark.parametrize("ids", [[], ["E99999"], ["E02100","E02001"]])
def test_reject_unverified(sandbox,ids):
    m = CaseMemory()
    with pytest.raises(ValueError):
        asyncio.run(m.store("case_010",ids))
    assert not list(m.directory.glob("*.md"))


def test_reopen_merge_alias_and_no_cross_case(sandbox):
    async def run():
        m = CaseMemory()
        await m.store("case_010",["E02106"])
        await m.store("case_010",["E02102"])
        old = m.index.read_bytes()
        await m.store("case_010",["E02102"])
        assert m.index.read_bytes() == old
        files = list(m.directory.glob("case_*.md"))
        assert len(files)==1
        meta = decode(files[0].read_text("utf-8"))
        assert set(meta)==set("type description case entities confidence evidence source".split())
        assert meta["evidence"]==["E02102","E02106"]
        fresh = CaseMemory()
        fresh.query="查 01566S-WIN16-IR$"
        prompt = await fresh.on_system_prompt(None,"")
        assert "E02102 E02106" in prompt
        fresh.query="查 172.16.66.37"
        assert "E02102" in await fresh.on_system_prompt(None,"")
        fresh.query="分析 case_001"
        assert "E02102" not in await fresh.on_system_prompt(None,"")
        assert normalize_entity("172.16.66.37")==normalize_entity("02694W-WIN10")
    asyncio.run(run())


def test_false_positive(sandbox):
    m = CaseMemory()
    with pytest.raises(ValueError):
        asyncio.run(m.store("case_010",["E02106"],"false_positive",""))
    asyncio.run(m.store("case_010",["E02106"],"false_positive","演示用人工核对记录"))
    assert "演示用人工核对记录" in m.index.read_text("utf-8")


@pytest.mark.parametrize("tool,path", [("Read",".env"),("Read","../config.py"),
                    ("Write","MEMORY.md"),("Edit","MEMORY.md"),("Read","C:/Windows/win.ini")])
def test_no_raw_file_access(sandbox,tool,path):
    m = CaseMemory()
    kw = dict(tool=next(t for t in m.file_tools if t.name==tool),
              tool_input={"file_path":str(m.directory/path)})
    result = asyncio.run(m.on_check_permission(None, kw, None))
    assert result.behavior == PermissionBehavior.DENY


def test_scope():
    ids = {"E02100","E02102","E02104"}
    assert select_facts("日志清除和密码重置",ids)=={"E02100","E02104"}
    assert select_facts("请记住 E02102",ids)=={"E02102"}


def test_trace(sandbox):
    data = {"1":dict(name="get_event",args='{"uid":"E02100"}',result="摘要 " + "x"*500,state="success")}
    path = export("sk-fakekey123",data,"[E02100]","输入 10 / 输出 5 token","记录")
    body = path.read_text("utf-8")
    assert path.parent == sandbox/"memory"/"traces"
    assert "get_event" in body and "token" in body and "E02100" in body
    assert "x"*250 not in body and "fakekey123" not in body


def test_agent_intercepts_bad_reference_offline(sandbox):
    from agentscope.message import UserMsg
    from agentscope.middleware import MiddlewareBase
    from agentscope.model import ChatResponse

    class FakeReply(MiddlewareBase):
        async def on_model_call(self, agent, input_kwargs, next_handler):
            return ChatResponse(content=[TextBlock(text="证据：[E99999]")], is_last=True)

    async def run():
        a = build_agent(api_key="test-only")
        a._model_call_middlewares.insert(0, FakeReply())
        answer = await a.reply(UserMsg(name="user", content="请记住 case_010 的证据"))
        assert "证据校验：不存在 E99999" in answer.get_text_content()
        assert not list(a.logsec_memory.directory.glob("case_*.md"))
    asyncio.run(run())
