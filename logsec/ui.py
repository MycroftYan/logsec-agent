"""第 6 周选项 C：实时列出工具，在本机导出每轮 Markdown 轨迹。"""
import asyncio
from datetime import datetime
import re
import sqlite3
from uuid import uuid4

from agentscope.event import EventType
from agentscope.message import Msg, UserMsg

import config
from logsec.evidence import check_evidence
from logsec.memory import MANUAL, safe_dir


def clean(text):
    text = re.sub(r"(?i)(?:sk-|ghp_|github_pat_)[a-z0-9_-]+", "[密钥已隐藏]", text)
    text = re.sub(r"(?i)((?:api[_-]?key|password|authorization|token)[\"']?\s*[:=]\s*).+",
                  r"\1[已隐藏]", text)
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)


def block(text):
    # 缩进代码块，防止日志中的 HTML、链接和反引号变成主动内容。
    return "\n".join("    " + line for line in clean(text).split("\n"))


def export(question, calls, answer, stats, notes):
    path = safe_dir("traces") / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.md"
    lines = ["# LogSec 调查记录", "## 提问", block(question), "## 调用顺序"]
    for n, call in enumerate(calls.values(), 1):
        lines += [f"### {n}. {call['name']}", block("参数 " + call["args"]),
                  block(call["state"] + " · " + call["result"][:240])]
    if not calls:
        lines.append("本轮未调用工具。")
    lines += ["## 回答", block(answer), "## 运行记录", block(stats + "\n" + notes)]
    with path.open("x", encoding="utf-8") as f:
        f.write("\n\n".join(lines) + "\n")
    return path


async def run_turn(agent, question):
    calls = {}
    final = None
    monitor = agent.logsec_monitor
    start = len(monitor.history) if monitor else 0
    print("\n正在分析…", flush=True)
    async for event in agent.reply_stream(UserMsg(name="user", content=question), yield_final_msg=True):
        if isinstance(event, Msg):
            final = event
            continue
        key = getattr(event, "tool_call_id", None)
        if event.type == EventType.TOOL_CALL_START:
            name = re.sub(r"[^A-Za-z0-9_.-]", "", event.tool_call_name)
            calls[key] = dict(name=name, args="", result="", state="未完成")
            print(f"  {len(calls)}. {name}", flush=True)
        elif key in calls:
            call = calls[key]
            if event.type == EventType.TOOL_CALL_DELTA:
                call["args"] += event.delta
            elif event.type == EventType.TOOL_RESULT_TEXT_DELTA:
                call["result"] = (call["result"] + event.delta)[:512]
            elif event.type == EventType.TOOL_RESULT_END:
                call["state"] = str(event.state)
                print(f"     {call['name']} · {call['state']} · " +
                      clean(call["result"]).replace("\n", " ")[:80], flush=True)
    if final is None:
        print("本轮没有完整回答。")
        return
    usage = final.usage
    cost = f"输入 {usage.input_tokens} / 输出 {usage.output_tokens} token" if usage else "未返回用量"
    stats = f"{len(calls)} 次工具调用 · {cost} · {final.finished_reason}"
    notes = [f"第 {n} 轮{kind}" for n,kind in monitor.history[start:]] if monitor else []
    if agent.logsec_memory and agent.logsec_memory.notice:
        notes.append(agent.logsec_memory.notice)
    answer = final.get_text_content()
    print("\n" + clean(answer) + "\n\n" + stats)
    try:
        path = export(question, calls, answer, stats, "\n".join(notes))
        print(f"轨迹已保存到 {path}")
        return path
    except OSError as exc:
        print("轨迹保存失败，请检查目录权限。", type(exc).__name__)


async def launch_fancy_ui(agent):
    print("每轮问答和工具摘要会保存在本机 memory/traces，请勿输入密钥或敏感数据。")
    if config.ENABLE_EVIDENCE_CHECK:
        print("离线核验示例  /check case_010 E02100 E99999")
    if agent.logsec_memory:
        print("手动记忆格式  确认误报 案件号 事件编号 理由  或  确认结论 案件号 事件编号 结论")
    while True:
        try:
            question = input("\nuser> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in ("quit", "exit"):
            break
        if not question:
            continue
        if question.startswith("/check") and config.ENABLE_EVIDENCE_CHECK:
            print(check_evidence(question, question) or "证据校验：所列编号存在，未发现案件不符。")
            continue
        if question.startswith(("确认误报", "确认结论")) and agent.logsec_memory:
            match = MANUAL.fullmatch(question)
            if not match:
                print("请填写类型、案件号、单个 uid 和 4–100 字理由，以空格分开。")
                continue
            kind, case, uid, reason = match.groups()
            try:
                print(await agent.logsec_memory.store(case, [uid],
                      "false_positive" if kind == "误报" else "confirmed", reason))
            except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
                print("保存失败", clean(str(exc)))
            continue
        try:
            task = asyncio.create_task(run_turn(agent, question))
            await task
        except asyncio.CancelledError:
            print("已中断本轮。")
        except Exception as exc:
            print(f"本轮失败（{type(exc).__name__}），未保存完整轨迹。"
                  "请用 python run.py test 检查本地功能；如为接口错误请检查网络和余额。")
