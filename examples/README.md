# examples：教学用的最小实现（不参与主流程）

这里的代码不是项目的一部分，只用来**看懂原理**。项目真正跑的是 `logsec/` 下的 AgentScope 版本。

## react_loop.py：手写 ReAct 循环

215 行（含注释）、不依赖任何 Agent 框架，工具是「四则运算 / 当前时间 / 数字统计」三个普通函数（和日志安全无关，方便看清楚循环本身）。

```powershell
# 在 logsec-agent 目录下
.venv\Scripts\python.exe examples\react_loop.py "23 * 17 + 9 等于多少？"
.venv\Scripts\python.exe examples\react_loop.py "这组数 12、7、19、24 的平均值是多少？把这个平均值乘以 3 结果又是多少？"
```

它做的事：

```python
messages = [system, user]
for step in range(MAX_STEPS):
    resp = POST /chat/completions(messages, tools=SCHEMAS)
    if resp 里没有 tool_calls:   return resp.content      # 结束
    messages.append(resp.message)                          # 必须原样回填
    for call in resp.tool_calls:
        result = TOOLS[name](**args)                       # 出错也返回文本
        messages.append({role: tool, tool_call_id: call.id, content: result})
```

## 和框架的关系

| 手写版 | AgentScope 版（项目里真正用的） |
|---|---|
| `for step in range(MAX_STEPS)` | `ReActConfig(max_iters=10)` |
| `SCHEMAS` + `TOOLS` 字典 | `Toolkit(tools=[FunctionTool(...)])` |
| 自己解析 `tool_calls`、自己回填 | 框架内部完成 |
| 没有上下文压缩，历史越滚越长 | `ContextConfig`：自动压缩 + 工具结果截断 |
| 没有权限控制 | 权限系统（只读工具自动放行） |
| `print` 打印每一步 | `reply_stream` 事件流 → `ConsoleRenderer` |
| 没有记忆 | `AgenticMemoryMiddleware` |

**先读 `react_loop.py`，再读 `logsec/agent.py`，就知道框架替我们做了什么。**