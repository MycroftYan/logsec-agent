# logsec-agent：日志安全分析对话智能体

[![tests](https://github.com/MycroftYan/logsec-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/MycroftYan/logsec-agent/actions/workflows/tests.yml)

一个能在终端里对话的“日志安全分析员”。你用中文提问（比如“case_000 里有没有暴力破解？”），
它会自己决定调用哪些日志查询工具、查到证据，再给出**带事件编号（uid）**的结论；查不到证据时会说“无法确定”，不许编造。

- 框架：[AgentScope 2.0.12](https://docs.agentscope.io/en/versions/2.0.12/index.md)（注意 2.x 和 1.x 的写法完全不同，查文档认准 2.0.12）
- 模型：DeepSeek `deepseek-flash`
- 数据：两份公开日志，已导入 SQLite（Windows 攻击样本 EVTX + Linux sshd 日志）
- 代码仓库：<https://github.com/MycroftYan/logsec-agent>
- 平台：macOS 与 Windows 11 已本机实测；Linux 通过 GitHub Actions 跑离线测试
- 课程：北航网安学院本科生科研课堂《日志安全智能体的组合架构与跨平台构建》

> **2026-12-30 最终状态**：`config.py` 六个功能开关**全部开启**——6 个只读工具、固定回答格式、上下文管理、长期记忆、证据校验、终端 fancy UI；**4 个测试文件 48 passed**（约 13–26 秒）。旧版“第 1–2 周最小版本 / 3 个工具 / 组件留空”的说法已过时，以本文件为准；仍未实现的是评测主循环与 20–30 题、网页/HTTP/服务/桌面、Linux 真实模型、预算护栏、多智能体（见“功能现状与后续待办”）。

---

## 5 分钟跑起来

需要 Python 3.11 或更高版本。推荐用 [uv](https://docs.astral.sh/uv/) 管理环境（没有 uv 也能用标准库 venv）。

### 最省事：一条命令（不用激活虚拟环境）

```powershell
cd logsec-agent
python run.py setup          # 只需一次：建 .venv + 装依赖
python run.py test           # 48 项离线测试（不调模型，约 13–26 秒）
python run.py ask "case_010 里发生了什么可疑行为？请给出证据"   # 单次提问，打印每一步
python run.py chat           # 多轮对话（fancy UI；/check、记忆、轨迹），exit 退出
```

`run.py` 会自动找到 `.venv` 里的 Python 再运行脚本，所以**不会出现“用错 Python 报 No module named 'agentscope'”**；数据库没建时它会自动先建库；没配 key 时会问一次并写进 `.env`。子命令：`chat` / `ask` / `setup` / `db` / `test` / `key`。

### API key 怎么给（4 种，优先级从高到低）

```powershell
python run.py chat --api-key sk-xxxxxxxx     # ① 跟着命令传（临时用；会留在 shell 历史）
$env:DEEPSEEK_API_KEY="sk-xxxxxxxx"          # ② 环境变量（本次终端有效）
copy .env.example .env                       # ③ 写进 .env（推荐，长期有效）
python run.py key                            # 查看/更换 key；--show 只看，--clear 删除
# ④ 都不做的话，第一次运行 run.py chat/ask 会问你要一次，输入不回显，自动写进 .env
```

优先级：`--api-key` > 环境变量 `DEEPSEEK_API_KEY` > `.env`；第 4 种只在前三者都没有时触发。
`.env` 已在 `.gitignore`，不会被提交，也不会随压缩包发出去；**不要把 key 写进代码、截图、报告或群聊**。
如果环境变量里有旧 key，它会压过 `.env`；先清掉（PowerShell `Remove-Item Env:DEEPSEEK_API_KEY`；bash `unset DEEPSEEK_API_KEY`）再用 `python run.py key --show` 确认来源。

> 为什么需要 `run.py`：直接 `python ask.py` 用的是系统 Python（本机是 3.14），依赖装在 `.venv` 里，会报 `ModuleNotFoundError: No module named 'agentscope'`。

### 手动方式（想看清楚每一步的话）

**macOS / Linux**

```bash
cd logsec-agent
uv venv --python 3.11 .venv          # 建虚拟环境（没有 uv 就用：python3 -m venv .venv）
source .venv/bin/activate            # 激活
uv pip install -r requirements.txt   # 装依赖（没有 uv 就用：pip install -r requirements.txt）
cp .env.example .env                 # 然后编辑 .env，填上 DeepSeek API key
python scripts/build_db.py           # 建数据库（1 秒左右）
python -m pytest                     # 48 项离线测试，应该全部通过
python ask.py "case_010 里发生了什么可疑行为？请给出证据"
python chat.py                       # 多轮对话，输入 exit 退出
```

**Windows（PowerShell）**

```powershell
cd logsec-agent
uv venv --python 3.11 .venv          # 没有 uv 就用：py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1           # 激活（cmd 里用 .venv\Scripts\activate.bat）
uv pip install -r requirements.txt   # 没有 uv 就用：pip install -r requirements.txt
copy .env.example .env               # 然后用记事本编辑 .env，填上 DeepSeek API key
python scripts\build_db.py
python -m pytest
python ask.py "case_010 里发生了什么可疑行为？请给出证据"
python chat.py
```

> 装 uv：macOS/Linux `curl -LsSf https://astral.sh/uv/install.sh | sh`；
> Windows `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`。
> 若没有 uv 且系统 Python 是 3.14，建议先装 uv，或先用 Python 3.11 建 `.venv`（实测环境为 3.11.5）。

---

## 现在能做什么（2026-12-30 最终版）

### 6 个只读日志工具

| 工具 | 作用 |
|---|---|
| `list_cases` | 列案件概况（250 个，30/页，提示翻页） |
| `search_events` | 按案件/关键词/EventID 搜事件（单页最多 20 条） |
| `get_event` | 按 uid 看单条事件全部字段（如 `E02100`；`E99999` 返回“没有 uid…”) |
| `get_event_context` | 看某条事件前后 N 秒、同案件内发生了什么（串攻击链） |
| `count_events` | 按 `ip` / `user` / `event_id` / `host` / `channel` 分组计数，回答“哪个 IP 最活跃” |
| `lookup_tactic` | 查 8 个 ATT&CK 战术的中文说明、常见技术、典型日志迹象与常见误报 |

全部 `is_read_only=True`（权限系统自动放行）；SQL 只查 `events`/`cases`，永不读 `labels`，也不返回原始文件名/战术标签。

### 固定回答格式

`ENABLE_ANSWER_FORMAT=True`：当问题要求判断 ATT&CK 战术时，系统提示词追加固定格式——
`战术判断：`（8 个英文战术名之一）/ `置信度：` / `证据：`（uid 列表 + 理由），方便第 7 周评测用正则抽取。

### 上下文管理

`ContextConfig(trigger_ratio=0.70, reserve_ratio=0.15, tool_result_limit=1600, compression_prompt=...)` + `ContextMonitor`：历史占窗口 70% 时压缩、保留最近 15%、单次工具结果超 1600 token 截断；`ContextMonitor` 在真实压缩时打印 `[上下文] 第 N 轮生成摘要/降级截断，保留消息 a → b`。压缩**不是每轮触发**；本次演示未触发，只有单测覆盖截断/监控钩子。

### 长期记忆

`CaseMemory(AgenticMemoryMiddleware)`：

- **触发**：只有用户明确说“**请记住** / 保存到长期记忆 / 保存结论”（且不是“别记住”等否定），回答完成后才保存。要求：回答 `completed`、**无“证据校验：”提示**、明确单一案件、引用的 uid 都在工具结果中出现过；按点名 uid 或“日志清除/密码重置/登录成功”等事件只保留对应 uid。
- **存储**：`memory/Memory/MEMORY.md`（索引）+ `case_XXX-<hash>.md`（一条结论一个文件，frontmatter 7 字段：`type/description/case/entities/confidence/evidence/source`）；写入前整批核对 uid 存在且属于该案，按案件+主机+事实合并，同一输入不重复写；**写入由程序完成**。
- **手动记忆**（fancy UI）：`确认误报 case_010 E02106 理由` / `确认结论 case_010 E02102 结论`（4–100 字；经 `store()` 核对）。
- **跨会话召回**：按案件号/实体/别名过滤 `MEMORY.md`（`01566S-WIN16-IR$`↔主机、`172.16.66.37`↔`02694w-win10`），新进程提问**要带案件号或实体/别名**，否则可能召回不到。
- **安全**：agent 挂了 `Read/Write/Edit` 文件工具，但 `Read` 只允许读本项目笔记、`Write/Edit` 一律拒绝；写入由程序核验后完成。
- **评测时**：关 `ENABLE_MEMORY` 或清空 `memory/Memory`，否则等于开卷。

示例：说 `请记住：case_010 中安全日志被清除` → 打印 `[长期记忆] 已核验并记录 case_010 的 1 条结论，证据 E02100`；退出重开，问 `上次确认的 case_010 结论有哪些？` 会读取笔记并回答（4 次调用、11,699 / 775、completed）。

### 证据校验

`EvidenceCheck` 在回答 `completed` / `exceed_max_iters` 后检查 5 位 E 编号：**是否存在、是否属于问题点名的案件**；有问题追加 `证据校验：不存在 E99999` / `不属于所问案件 …` / `未引用事件 uid`。

- `/check case_010 E02100 E99999` 用同一函数做离线核验（输出 `证据校验：不存在 E99999`）。
- **边界**：只查存在性与案件归属，**不判断语义是否支持、不自动重跑**；记忆的 `confidence: 已核实` 也只表示“uid 存在且来自工具结果”。
- 答案含“证据校验：”会阻止记忆保存（先处理提示，再记住）。

### 终端 fancy UI 与轨迹

`ENABLE_FANCY_UI=True` 时 `chat` 走 `logsec/ui.py` 的 `launch_fancy_ui`（`ask` 仍用 ConsoleRenderer）：

- 每轮打印工具调用摘要与回答；`/check`、`确认误报/确认结论`；`exit`/`quit`/Ctrl+D 退出。
- 每轮自动导出 `memory/traces/<YYYYMMDD-HHMMSS>-<8hex>.md`（提问、调用序列/参数/结果摘要、回答、token、上下文/记忆提示）；`clean()` 会掩码 `sk-`/`ghp_`/`github_pat_` 及 api key/password/token。
- **`memory/`（含 `Memory`、`traces`）已 gitignore；traces 含会话内容，不要提交或公开分享。**

### 可选配置：`--base-url` 与 `--thinking`

```bash
python run.py ask "case_010 里发生了什么可疑行为？" --base-url https://平台地址/v1
python run.py chat --thinking off
```

- `--base-url` / `DEEPSEEK_BASE_URL`：第三方/中转 OpenAI 兼容地址；自定义地址时启用 `CompatDeepSeekChatFormatter`（去掉 tool 消息的 `name` 字段，规避个别平台 HTTP 422）；不填则用 DeepSeek 官方地址。
- `--thinking on/off/auto` / `DEEPSEEK_THINKING`：思考模式；`off` 可减少输出 token 与等待。
- 优先级均为 命令行 > 环境变量 > `.env`；**这两项只做了离线单测，未做真实调用验证**。使用第三方地址时日志内容与 key 会发往该服务，请只选可信平台。

---

## 实测记录（2026-12-30，最终代码、全开关）

### 测试

`python run.py test` → **48 passed**（三次实测 26.14 s / 18.89 s / 13.53 s，约 13–26 秒；机器负载不同）。4 个测试文件：`test_tools.py`（6 工具、labels 不泄露）、`test_week4_6.py`（上下文截断、记忆、证据、轨迹、开关）、`test_base_url.py`、`test_thinking.py`。

### case_010（新）

`python run.py ask "case_010 里发生了什么可疑行为？请给出证据"` → **11 次工具调用、33,329 in / 2,268 out、completed**；工具：`list_cases`、`search_events`、`get_event`×7、`get_event_context(E02100, 60)`、`lookup_tactic(Persistence)`；回答含 `## 结论`、`## 证据清单`（表格）、`## 补充说明`；无证据校验警告。结论与旧版一致：清日志 1102 → Administrator 远程登录 4624 → IPC$ samr/lsarpc → 尝试改机器账户密码 4724 → 机器账户 Kerberos 登录；并明确“没有 Sysmon 进程创建日志，不能断定工具；4724 只是尝试，日志没证明成功”。

> 旧版 `case_010` 为 11 次 / 27,441 in / 2,828 out（2026-11-18）、23,527 / 2,707（2026-12-30 旧代码）。最终版因多调了时间窗/战术工具，token **更高**（33,329 / 2,268）；这是合理增加，不要写成“token 下降”。

### case_000（新）：加统计工具前后

| 版本 | 工具调用 | 输入 token | 输出 token | 结束原因 |
|---|---|---|---|---|
| 旧版（2026-11-18，无 `count_events`） | 28 次 | 120,162 | 5,662 | `exceed_max_iters` |
| 最终版（2026-12-30） | **15 次**（6 次 `count_events`） | **62,896** | **2,006** | **completed** |

即调用降约 46%、输入 token 降约 48%；答案：520 条 Failed password、23 个来源 IP、最活跃 `183.62.140.253`（867 条事件 / 286 条失败口令）、唯一成功登录 E00956（fztu / 119.137.62.142，与爆破无关）。完整记录见 `docs/demo-case000-ssh.md`（旧版）；新版数字见上表。

### 多轮 + 记忆 + 证据校验（fancy UI，`run.py chat`）

| 轮次 | 结果 |
|---|---|
| 第 1 轮 `case_010 有几条登录成功的事件？` | 5 次调用、21,405 / 601、completed；答案列 E02102、E02106；轨迹 `memory/traces/20261230-192632-2c1f8bf9.md` |
| 第 2 轮 `请记住：case_010 中安全日志被清除` | 1 次调用、14,878 / 233；打印 `[长期记忆] 已核验并记录 case_010 的 1 条结论，证据 E02100`；轨迹 `…-1348b825.md` |
| 手动 `确认结论 case_010 E02102 Administrator 从 172.16.66.37 远程登录` | 打印 `已核验并记录 case_010 的 1 条结论，证据 E02102` |
| `/check case_010 E02100 E99999` | `证据校验：不存在 E99999` |
| 新进程 `ask "上次确认的 case_010 结论有哪些？"` | 4 次调用（Read 2 个笔记 + `get_event`×2）、11,699 / 775、completed；两条结论带 uid |

记忆结果：`memory/Memory/MEMORY.md`（2 行）+ `case_010-54400b9da07b047b.md`（confirmed，E02102）+ `case_010-ed08f7c3ed960a93.md`（fact，E02100）。

### 更早的历史实测（保留作沿革）

2026-11-18（旧代码、3 工具、9 测试）：`run.py test` 9 passed（5.14 s）；case_010 11 次 / 27,441 / 2,828；case_000 28 次 / 120,162 / 5,662 / `exceed_max_iters`；多轮第二轮 4,719 token。2026-12-30 旧代码复测：case_010 23,527 / 2,707；多轮 4,750 / 297 与 5,060 / 228；9 passed（12.84 s）。旧数字不代表最终代码。

> **口径**：token 是本次回答所有模型调用之和（`usage`），不是单次请求或日志大小；会随工具选择、上下文、模型输出波动。上下文压缩本次演示**未触发**；`--base-url`/`--thinking` 仅离线单测。**当前没有成规模准确率数据**（`eval/questions.json` 只有 3 道示例题，评测主循环未写），不要写“准确率 xx%”。

---

## 数据说明

| 表 | 内容 | 谁能读 |
|---|---|---|
| `events` | 6,633 条事件。`uid`（如 `E00042`）、`case_id`、时间、主机、日志通道、EventID、一行摘要、其余字段（JSON） | agent 工具 |
| `cases` | 250 个案件的概况：类型、事件数、主机、时间范围 | agent 工具 |
| `labels` | 标准答案：原始文件名 + ATT&CK 战术 | **只有评测脚本（及测试的泄露检查）** |

- `case_000`：Linux sshd 日志（2,000 行，来自 [loghub](https://github.com/logpai/loghub)），520 条 Failed password。原日志没有年份，时间存成 `MM-DD HH:MM:SS`。没有战术标签（labels 里为“未标注”）。
- `case_001`～`case_249`：每个对应一个 Windows EVTX 攻击样本（来自 [EVTX-ATTACK-SAMPLES](https://github.com/sbousseaden/EVTX-ATTACK-SAMPLES)），共 4,633 条事件、8 种战术。
- **为什么要藏文件名**：EVTX 文件名里常直接写着技术名（如 `...Mimikatz...`），等于答案。所以案件编号是打乱的；任何 agent 工具都不能返回 `labels` 表、文件名或战术标签（测试会逐条检查）。
- 已知局限：数据全部是攻击样本，**没有正常业务日志，无法评价误报**。
- 许可：EVTX-ATTACK-SAMPLES 为 **GPL-3.0**；Loghub 免费用于研究/学术，请引用其论文；详见 `NOTICE.md`。

---

## 目录结构

```
logsec-agent/                      约 2,900 行 Python（23 个 .py）
├── README.md            本文件
├── NOTICE.md            代码与数据来源、许可说明
├── requirements.txt     依赖（agentscope==2.0.12、python-dotenv、pytest）
├── .env.example         API key / base-url / thinking 模板（复制成 .env 再填；.env 不提交）
├── config.py            路径、模型名、输出上限、6 个功能开关（最终版全部 True）
├── run.py               一条命令启动（自动找 .venv 的 Python；子命令 chat/ask/setup/db/test/key）
├── ask.py               单次提问，打印工具调用过程（演示 ReAct 用）
├── chat.py              多轮对话（fancy UI：/check、记忆、轨迹）
├── docs/                设计文档与实测记录
│   ├── 02-系统方案设计_v0.4.md   小组方案（顶部有 2026-12-30 状态更新；§6–8 为设计快照）
│   ├── demo-case010.md / demo-case000-ssh.md / demo-chat.md   旧版实测记录（含 .log）
│   └── 测试数据说明.md          两份数据的来源、规模与局限
├── examples/            教学用最小实现（不参与主流程）
│   └── react_loop.py    手写 ReAct 循环，215 行（含注释），工具是计算 / 时间 / 统计
├── logsec/              agent 本体
│   ├── agent.py         组装 agent：模型 + 6 工具 + 提示词 + 上下文/记忆/证据组件
│   ├── tools.py         3 个基础只读工具 + build_tools()
│   ├── tools_week3.py   新增 3 工具：get_event_context / count_events / lookup_tactic
│   ├── prompts.py       系统提示词 + 固定回答格式（answer_format_prompt）
│   ├── context.py       ContextConfig + ContextMonitor
│   ├── memory.py        CaseMemory：显式“请记住”、手动确认、按案/实体召回、笔记 store
│   ├── evidence.py      check_evidence + EvidenceCheck 中间件
│   ├── ui.py            launch_fancy_ui：/check、手动记忆、memory/traces 轨迹
│   ├── compat.py        第三方 base-url 的 formatter（去 tool name）
│   ├── db.py            只读打开数据库（mode=ro）
│   ├── errors.py        友好的中文错误提示
├── scripts/
│   └── build_db.py      把原始日志导入 SQLite（可重复运行）
├── eval/                评测（未完成）
│   ├── questions.json   3 道示例题
│   └── run_eval.py      读标准答案已写好；extract_tactic() 与主循环待实现
├── tests/               4 个文件 48 项离线测试
│   ├── test_tools.py    6 工具、labels 不泄露、回答格式
│   ├── test_week4_6.py  上下文截断、记忆、证据、轨迹、开关、权限
│   ├── test_base_url.py 第三方地址与兼容 formatter
│   └── test_thinking.py 思考模式开关
├── data/
│   ├── raw/             原始日志（evtx_data.csv、OpenSSH_2k.log）
│   ├── attack_tactics.json   8 个 ATT&CK 战术说明
│   └── logsec.db        build_db.py 生成的数据库（不提交，可随时重建）
└── memory/              运行时生成：Memory/（笔记）与 traces/（轨迹），已 gitignore
```

**ReAct 循环在哪里**：循环本体不在本仓库，在 AgentScope 的 `agentscope/agent/_agent.py`（`reply_stream()` → `_reply()` → `_reply_impl()` 的 Step 3 `while True`；`_next_action()` 决定 `Exit / Reasoning / Acting`；到 `max_iters` 时注入“总结、别再调工具”并 `tool_choice="none"`）。本仓库只配置 `ReActConfig(max_iters=...)`、`Toolkit`、`middlewares`、`context_config`；`examples/react_loop.py` 是去掉框架的 215 行教学对照版。

---

## 功能现状与后续待办

### 已完成（最终版）

- [x] `scripts/build_db.py`：两份日志导入 SQLite，三张表，可重复运行
- [x] 6 个只读工具（见上表），带条数上限、翻页提示、uid、不泄露 labels
- [x] ReAct agent（AgentScope `Agent`）+ 中文系统提示词 + 固定战术回答格式
- [x] 上下文管理（`ContextConfig` + `ContextMonitor`）
- [x] 长期记忆（`CaseMemory`：显式“请记住”、手动“确认误报/确认结论”、跨会话召回、alias 归一）
- [x] 证据校验（存在性 + 案件归属、`/check`；不查语义、不自动重跑）
- [x] 终端 fancy UI（`/check`、手动记忆、每轮轨迹导出）
- [x] `--base-url` / `--thinking` 配置（仅离线单测）
- [x] 48 项离线测试、GitHub Actions（Linux）、macOS/Windows 实测、`run.py` 跨平台入口
- [x] 调研与设计文档（7 套系统、四层组合架构、方案 v0.4、实测记录、NOTICE）

### 仍未实现 / 未验证（如实）

- [ ] **评测主循环**：`eval/run_eval.py` 的 `extract_tactic()`、逐案提问/对比 labels、`eval/results_<日期>.csv`
- [ ] 20–30 题评测、组件开/关对比（当前只有 3 道示例题，**没有准确率数据**）
- [ ] 网页 / HTTP 服务 / 桌面打包（目前只有终端）
- [ ] Linux 上用真实模型跑完整对话（Linux 仅 CI 离线测试）
- [ ] 预算/时间护栏（仍只有 `MAX_ITERS=10`；可参考 APT-Hunter 40 轮/900 秒/连续 3 次失败）
- [ ] 多智能体协作（如分析员 + 复核员）；正常日志/误报评测
- [ ] 上下文压缩的演示触发（单测覆盖）、`--base-url`/`--thinking` 真实调用验证

### 下一步（W7 评测 / W8 收尾）

1. **评测**：把 `eval/questions.json` 扩到 20–30 题（覆盖 8 类战术；当前仅 q1 case_010、q2 case_004、q3 case_000）；实现 `extract_tactic()` 与主循环；每个案件新建 agent，避免上一题对话影响下一题；记录对错、token、工具调用次数；结果存 `eval/results_<日期>.csv`。
2. **四指标**：战术判断准确率、证据有效率、平均工具调用次数、平均 token；做组件开/关对比（工具/格式/上下文/记忆/证据/UI）。
3. **注意**：评测时关掉长期记忆或清空 `memory/`，否则等于开卷；Sysmon 的 `RuleName` 有时直接写技术名（如 `technique_name=Credential Dumping`），可做“屏蔽 RuleName”对比；249 个案件全跑较花钱，先 20–30 个。
4. **可选增强**：预算/时间护栏、网页/HTTP 服务/桌面、Linux 真实模型、正常日志误报、多智能体、`--base-url`/`--thinking` 真实调用。

**做开/关对比**：把 `config.py` 对应开关改回 `False` 再重启（`ENABLE_EXTRA_TOOLS` / `ENABLE_ANSWER_FORMAT` / `ENABLE_CONTEXT_MANAGEMENT` / `ENABLE_MEMORY` / `ENABLE_EVIDENCE_CHECK` / `ENABLE_FANCY_UI`）；`ENABLE_FANCY_UI=False` 时 `chat` 回到 AgentScope `launch_console`。改完跑 `python run.py test` 必须仍全绿。

**加/改一个工具**：在 `logsec/tools.py` 或 `tools_week3.py` 写普通函数（函数名=工具名；docstring 第一段是给模型的说明、`Args:` 写参数；返回紧凑文字、用 `config.MAX_ROWS` 设上限；SQL 用占位符，枚举参数先白名单校验）→ 在 `build_tools()`/`extra_tools()` 加 `FunctionTool(fn, is_read_only=True)` → 在 `tests/test_tools.py` 加测试并跑 `python run.py test` → `python run.py ask "..."` 观察调用；涉及新表/新字段先改 `scripts/build_db.py` 再 `python run.py db`。**只有只读工具才标 `is_read_only=True`**。

**跑评测**（需 `.venv` 解释器；`run.py` 没有 eval 子命令）：Windows `.venv\Scripts\python.exe eval\run_eval.py`；macOS/Linux `.venv/bin/python eval/run_eval.py`。当前运行会打印 249 个有标签案件的战术分布，然后提示“第 7 周任务，尚未实现”。

---

## 常见问题

**Q：问一句程序就退出了，是不是不能多轮对话？**
`ask.py` 是刻意做成“单次提问、打印每一步”的演示工具；多轮对话用 `python run.py chat`（fancy UI），同一次运行里会记住前文。**“多轮会话”与“长期记忆”是两件事**：前者靠框架会话状态，关掉就忘；后者要在对话里明确说“请记住…”，跨会话按案件/实体召回（见“长期记忆”）。

**Q：报 `ModuleNotFoundError: No module named 'agentscope'`？**
用了系统 Python 直接跑脚本，而依赖装在 `.venv` 里。用 `python run.py chat/ask`（自动找 `.venv`），或先 `.venv\Scripts\Activate.ps1` 激活虚拟环境。

**Q：说“请记住”却没保存 / 重启后没记住？**
保存需要：明确说“请记住/保存结论”、回答 `completed`、无证据校验警告、单一案件、uid 都在工具结果里出现过；看终端是否打印 `[长期记忆] …`。重启后提问要带**案件号或实体/别名**（如 `case_010`、`172.16.66.37`、`01566S-WIN16-IR$`），否则索引过滤可能召回不到。可检查 `memory/Memory/`；评测时关记忆或清空 `memory/`。

**Q：`/check` 是什么？`确认误报/确认结论` 怎么用？**
`/check case_010 E02100 E99999` 离线核验 E 编号是否存在、是否属于所问案件（同一函数也用于回答后的证据校验）。`确认误报 case_010 E02106 理由` / `确认结论 case_010 E02102 结论` 用于手动写记忆（4–100 字，经 `store()` 核对）；只在 fancy UI 里可用。

**Q：key 无效/余额不足，或提示“找不到 DEEPSEEK_API_KEY”？**
到 <https://platform.deepseek.com/api_keys> 检查 key 与余额；`python run.py key --show` 看当前 key 与来源；确认没有旧环境变量覆盖 `.env`；`python run.py key` 更换、`--clear` 清 `.env`。`run.py chat/ask` 首次运行会问一次并写 `.env`；手动方式请复制 `.env.example`。

**Q：`--base-url` 报 HTTP 422？`--thinking off` 有什么用？**
自定义地址会自动启用 `CompatDeepSeekChatFormatter`（去掉 tool 消息的 `name`）；仍报错请检查地址是否 OpenAI 兼容、模型名是否存在；`--thinking off` 减少输出 token 与等待。两项均仅离线单测，未真实调用验证。

**Q：一次提问要花多少 token？为什么现在 `case_000` 不再 `exceed_max_iters`？**
最终版 case_010 为 11 次调用、33,329 in / 2,268 out；case_000 为 15 次（6 次 `count_events`）、62,896 / 2,006、completed（旧版 28 次 / 120,162 / 5,662 / `exceed_max_iters` 是历史对照）。token 是本次回答所有模型调用之和，会随工具选择、上下文、模型输出波动。更复杂问题仍可能撞 `MAX_ITERS=10`，`--max-iters` 只是多跑，根本靠预算护栏/更好工具。

**Q：`labels` 能不能给工具读？**
不能。工具 SQL 只查 `events`/`cases`；测试会扫描工具源码有无 `FROM/JOIN labels`，并把 6,633 条事件、250 个案件全查一遍，确认输出无原始文件名与战术标签。只有评测脚本（及测试的泄露检查）读 `labels`。

**Q：为什么工具调用不需要我确认？agent 能写文件吗？**
AgentScope 2.x 的 `FunctionTool` 默认每次调用都要确认；6 个日志工具标了 `is_read_only=True`，走“只读快速通道”自动放行。记忆中间件另挂 `Read/Write/Edit`，但 `Read` 仅允许读本项目笔记、`Write/Edit` 一律拒绝，写入由程序核验后完成。以后新加会写东西的工具，**不要**随手标只读。

**Q：Windows 上中文乱码或 `UnicodeEncodeError`？**
`run.py` 已给子进程强制 UTF-8；`ask.py`/`chat.py` 也重设 stdout。仍有问题可先 `$env:PYTHONUTF8=1`（PowerShell）或 `set PYTHONUTF8=1`（cmd），或换 Windows Terminal。

**Q：Windows PowerShell 激活虚拟环境时报“禁止运行脚本”？**
运行一次 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，或改用 cmd 的 `.venv\Scripts\activate.bat`，或直接用 `python run.py ...`。

**Q：重新建库时报“文件被占用”（Windows）？**
关掉正在运行的 `chat.py` 和打开着 `logsec.db` 的软件（如 DB Browser for SQLite）再试。

**Q：运行时提示“[第 X 周任务，尚未实现]”？**
现在只剩 `eval/run_eval.py` 的主循环会这样提示；其它功能（工具/上下文/记忆/证据/UI）均已实现。若把 `ENABLE_*` 开关改回 `True` 后又出现该提示，说明你改动了尚未实现的代码，请检查对应文件或先改回 `False`。

**Q：日志里的 `RuleName` 字段写着 `technique_name=Credential Dumping`，这算泄露答案吗？**
不算我们泄露的：这是 Sysmon 配置里检测规则的命中名，是日志本身的内容（真实环境中分析员也看得到）。但它确实是很强的线索，做评测时可以加一组“屏蔽 RuleName”的对比实验。

**Q：想换更强的模型？**
改 `config.py` 里的 `MODEL_NAME = "deepseek-v4-pro"`，或临时 `--model deepseek-v4-pro`。

---

## 许可与来源

- 代码由课程小组成员编写；框架依赖 AgentScope（Apache-2.0）。
- 数据：Windows 日志来自 `sbousseaden/EVTX-ATTACK-SAMPLES`（**GPL-3.0**）；SSH 日志来自 `logpai/loghub`（免费用于研究/学术，请引用其论文）。
- 设计参考：APT-Hunter（GPL-3.0，只借设计、未复制代码）、Ariadne（Crepco 的 LLM 智能体版 + 多源日志溯源版）、ZettelForge（MIT，未部署）、Agent-Kernel（Apache-2.0，设计参考）。详见 `NOTICE.md` 与 `docs/02-系统方案设计_v0.4.md`。
- 本仓库与 `docs/` 中不包含真实 API key；`.env`、`.venv/`、`data/logsec.db`、`memory/` 不提交。
