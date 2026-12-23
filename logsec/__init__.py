"""logsec：日志安全分析对话智能体的代码都在这个文件夹里。

  agent.py        组装 ReAct agent（模型 + 工具 + 提示词）
  tools.py        3 个只读日志工具（已完成）
  prompts.py      系统提示词 + 固定回答格式要求
  db.py           只读打开数据库
  errors.py       友好的中文错误提示
  tools_week3.py  补充工具：时间窗上下文 / 分组统计 / ATT&CK 战术说明
  context.py      第 4 周占位：上下文管理
  memory.py       第 5 周占位：长期记忆
  evidence.py     第 6 周占位：证据校验
  ui.py           第 6 周占位：界面 / 轨迹展示
"""
