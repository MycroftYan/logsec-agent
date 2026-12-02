"""手写一个通用 ReAct 循环（不依赖任何 Agent 框架，215 行（含注释））。

ReAct = Reasoning + Acting。循环就四步：

    ① 把「历史对话 + 工具列表」发给模型
    ② 模型要么直接回答（结束），要么返回「我要调某个工具，参数是 …」
    ③ 我们执行工具，把结果作为一条 tool 消息追加进历史
    ④ 回到 ①，直到模型不再调工具（或超过最大步数）

这个例子和日志安全无关：工具是「四则运算 / 当前时间 / 数字统计」三个普通 Python 函数。
模型用任意 OpenAI 兼容接口（默认 DeepSeek）。

运行（在 logsec-agent 目录下）：
    .venv\\Scripts\\python.exe examples/react_loop.py "23 * 17 + 9 等于多少？"
    .venv\\Scripts\\python.exe examples/react_loop.py "问题1" "问题2"
    # macOS / Linux: .venv/bin/python examples/react_loop.py "..."

API key：优先读环境变量 DEEPSEEK_API_KEY，其次读项目根目录的 .env。
"""

import ast
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
MODEL = os.getenv("REACT_MODEL", "deepseek-flash")
MAX_STEPS = int(os.getenv("REACT_MAX_STEPS", "8"))
HTTP_TIMEOUT = 60

SYSTEM_PROMPT = (
    "你是一个会使用工具的助手。需要计算、查时间或统计数字时调用工具，不要凭空猜；"
    "收集到足够信息后直接给出最终回答。用中文，简洁。"
)


# ---------------------------------------------------------------------------
# 一、工具：就是普通 Python 函数，docstring 和 schema 是给模型看的说明书
# ---------------------------------------------------------------------------
_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Load,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.USub, ast.UAdd,
)


def calc(expression: str) -> str:
    """计算四则运算表达式，支持 + - * / ** % 和括号。

    Args:
        expression: 要计算的表达式，例如 "23*17+9"。
    """
    node = ast.parse(expression, mode="eval")
    for sub in ast.walk(node):
        if not isinstance(sub, _ALLOWED_NODES):
            raise ValueError(f"表达式里含不支持的语法：{type(sub).__name__}")
    # 用白名单 AST 代替 eval，防止模型塞进 __import__("os") 之类的代码
    value = eval(compile(node, "<calc>", "eval"), {"__builtins__": {}}, {})
    return f"{value}"


def now() -> str:
    """返回当前本地日期时间，格式 YYYY-MM-DD HH:MM:SS。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def stats(numbers: list[float]) -> str:
    """统计一组数字：个数、总和、平均值。

    Args:
        numbers: 数字数组，例如 [12, 7, 19, 24]。
    """
    if not numbers:
        return "空数组，无法统计"
    total = sum(numbers)
    return f"个数 {len(numbers)}，总和 {total}，平均 {total / len(numbers):.4g}"


TOOLS = {"calc": calc, "now": now, "stats": stats}

# 工具说明书（JSON Schema）。模型看的是这段，不是 docstring。
SCHEMAS = [
    {"type": "function", "function": {
        "name": "calc",
        "description": "计算四则运算表达式，支持 + - * / ** % 和括号。",
        "parameters": {"type": "object",
                       "properties": {"expression": {"type": "string",
                                                     "description": "要计算的表达式，如 23*17+9"}},
                       "required": ["expression"]},
    }},
    {"type": "function", "function": {
        "name": "now",
        "description": "获取当前本地日期时间。",
        "parameters": {"type": "object", "properties": {}},
    }},
    {"type": "function", "function": {
        "name": "stats",
        "description": "统计一组数字的个数、总和、平均值。",
        "parameters": {"type": "object",
                       "properties": {"numbers": {"type": "array", "items": {"type": "number"},
                                                  "description": "数字数组"}},
                       "required": ["numbers"]},
    }},
]


# ---------------------------------------------------------------------------
# 二、和模型说话：一次 HTTP 请求，失败重试
# ---------------------------------------------------------------------------
def load_api_key() -> str:
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    for env_file in (Path(__file__).resolve().parent.parent / ".env", Path.cwd() / ".env"):
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line.startswith("DEEPSEEK_API_KEY="):
                    return line.split("=", 1)[1].strip()
    raise SystemExit("没有找到 DEEPSEEK_API_KEY：设置环境变量，或在 logsec-agent/.env 里写一行。")


API_KEY = load_api_key()


def ask_model(messages: list[dict]) -> dict:
    """调一次 /chat/completions，返回完整的 JSON（含 choices 和 usage）。"""
    payload = {"model": MODEL, "messages": messages, "tools": SCHEMAS, "temperature": 0}
    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    for attempt in range(3):
        try:
            resp = requests.post(f"{BASE_URL}/chat/completions",
                                 headers=headers, json=payload, timeout=HTTP_TIMEOUT)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 500, 502, 503):  # 限流或服务端抖动，退避重试
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("重试 3 次仍然失败")


# ---------------------------------------------------------------------------
# 三、循环本体：这一段就是 ReAct
# ---------------------------------------------------------------------------
def run(question: str) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    total_in = total_out = 0

    for step in range(1, MAX_STEPS + 1):
        print(f"\n── step {step} ──")
        data = ask_model(messages)

        usage = data.get("usage") or {}
        total_in += usage.get("prompt_tokens", 0)
        total_out += usage.get("completion_tokens", 0)

        message = data["choices"][0]["message"]
        content = (message.get("content") or "").strip()
        tool_calls = message.get("tool_calls") or []

        if content:
            print(f"想法：{content.splitlines()[0][:120]}")

        # 没有工具调用 = 模型认为可以回答了，循环结束
        if not tool_calls:
            print(f"\n最终回答：{content}")
            print(f"（共 {step} 步，输入 {total_in} / 输出 {total_out} token）")
            return content

        # 关键 1：带 tool_calls 的 assistant 消息必须原样存回历史，
        # 否则下一轮模型看不到"我刚调过什么、id 是多少"，会拒绝继续。
        messages.append(message)

        for call in tool_calls:
            name = call["function"]["name"]
            raw_args = call["function"].get("arguments") or "{}"
            print(f"工具：{name}({raw_args})")
            try:
                args = json.loads(raw_args) if raw_args.strip() else {}
                result = TOOLS[name](**args)  # 参数名对不上会抛 TypeError
            except KeyError:
                result = f"没有这个工具：{name}。可用：{', '.join(TOOLS)}"
            except Exception as exc:  # 工具报错不崩，把错误文本交回给模型
                result = f"工具执行出错：{type(exc).__name__}: {exc}"
            print(f"结果：{str(result)[:160]}")

            # 关键 2：tool 消息必须带上 tool_call_id，和上面的调用一一对应
            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": str(result),
            })

    print(f"\n达到最大步数 {MAX_STEPS}，强制结束。")
    return "（未能在步数上限内给出最终回答）"


if __name__ == "__main__":
    questions = sys.argv[1:] or ["23 * 17 + 9 等于多少？"]
    for q in questions:
        print("=" * 64)
        print(f"问题：{q}")
        run(q)
