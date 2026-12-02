"""【第 5 周 · 同学 D】长期记忆 —— 目前只有占位，需要你来实现。

背景：
  现在每次启动 agent 都是"失忆"的。长期记忆让 agent 把重要结论写成 Markdown 文件，
  下次启动还能读到。

我们借的是 ZettelForge（课程给定的记忆/知识库系统）的"笔记模型"，但不用它的代码：
  它 Windows 上跑不了（顶层 import fcntl）、依赖 lancedb/pyarrow/fastembed 太重、文档漂移十几处。
  只抄 5 点（详见 docs/02-系统方案设计_v0.4.md 第 6 节的「记忆」一行）：
    ① 原子笔记：一个结论一个 .md，frontmatter 写类型/说明/实体/证据/来源
    ② 两阶段写入：写之前先看索引，有同类结论就合并，没有才新建（别直接覆盖）
    ③ 实体别名归一：01566S-WIN16-IR$ = 01566s-win16-ir.threebeesco.com，问"那台机器"也能查到
    ④ 检索：MEMORY.md 当索引进提示词，框架还会按问题异步挑相关文件
    ⑤ 出处：每条结论必须带 evidence uid；uid 对不上的结论不写进记忆

要做什么：
  1. 实现 make_memory_middleware()，返回 AgenticMemoryMiddleware(workdir=...)。
     workdir 用 config.PROJECT_DIR / "memory"（.gitignore 已排除这个目录）。
     框架会在 workdir/Memory/ 下存笔记，索引文件是 workdir/Memory/MEMORY.md，
     并把它拼进系统提示词（默认上限 4,000 token）。
  2. 记忆中间件需要 Read / Write / Edit 三个内置工具，并且要允许它们写 workdir：
     在 logsec/agent.py 里把这三个工具加进 Toolkit，并按文档设置
     PermissionMode.ACCEPT_EDITS + working_directories（只放行 memory 目录，别放行整个项目）。
  3. 在系统提示词里规定"记什么、不记什么"，并给出笔记模板（frontmatter 至少要有
     type 和 description，框架靠这两个字段挑相关记忆）：
       记：已确认的结论（如"case_010：清日志后远程改机器账户密码"）、常见误报；
       不记：未经证实的猜测、原始日志大段内容。
  4. 想一想评测时的问题：如果记忆里存了某个案件的结论，再评测同一个案件就等于"开卷"了。
     评测时应该清空或关闭记忆，写在你的说明里。

怎么算做完（验收）：
  - config.ENABLE_MEMORY = True 后，第一次 chat.py 里让 agent 分析一个案件并要求它记住结论；
    退出、重新启动 chat.py，问"你之前对 case_xxx 的结论是什么"，它能答上来并带 uid；
  - memory/Memory/ 下的 .md 文件符合第 6 节「记忆」一行的格式（frontmatter 齐全、evidence 里的 uid 都能查到）；
  - 第二次分析同一案件，工具调用次数和 token 明显下降（把两次数字记下来，第 7 周做开/关对比）。

参考文档：
  https://docs.agentscope.io/en/versions/2.0.12/building-blocks/long-term-memory.md （Agentic Memory 一节）
  https://docs.agentscope.io/en/versions/2.0.12/building-blocks/permission-system/permission-mode.md
"""

from logsec.errors import not_done_yet


def make_memory_middleware():
    """（待实现）返回 agentscope.middleware.AgenticMemoryMiddleware(workdir=...)。"""
    not_done_yet("第 5 周", "长期记忆（AgenticMemoryMiddleware）", "logsec/memory.py")
