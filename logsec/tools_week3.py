"""补齐的 3 个只读日志工具：时间窗上下文 / 分组统计 / ATT&CK 战术说明。

三个工具都遵守与 logsec/tools.py 相同的规矩：
  - 只读：只用 connect_readonly()，不写库；
  - 不泄露答案：只查 events / cases 两张表，永远不碰 labels 表，也不返回原始文件名或战术标签；
  - 输出紧凑、有条数上限，并提示还有多少条没显示。

写法：普通函数 + 中文 docstring（第一段是给模型看的说明，Args 写参数），
再由 extra_tools() 包装成 FunctionTool（is_read_only=True，权限系统自动放行）。
"""

import json
import re
from collections import Counter
from datetime import datetime, timedelta

from agentscope.tool import FunctionTool

import config
from logsec.db import connect_readonly

TACTICS_FILE = config.PROJECT_DIR / "data" / "attack_tactics.json"

# group_by 白名单：只允许按这些字段分组，避免把模型给的字符串拼进 SQL
SQL_GROUP_COLUMNS = {
    "event_id": "event_id",
    "host": "host",
    "channel": "channel",
}
# 存在 fields_json 里的字段：按顺序取第一个有值的（SSH 用 ip/user，Windows 用 IpAddress/TargetUserName 等）
JSON_GROUP_KEYS = {
    "ip": ("ip", "IpAddress"),
    "user": ("user", "TargetUserName", "SubjectUserName"),
}
GROUP_LABELS = {
    "event_id": "EventID",
    "host": "主机",
    "channel": "日志通道",
    "ip": "来源 IP",
    "user": "用户名",
}


def _short_time(t: str | None) -> str:
    """'2019-08-04 08:56:16.228363' -> '2019-08-04 08:56:16'，省 token。"""
    return (t or "")[:19]


def _case_exists(con, case_id: str) -> bool:
    return con.execute("SELECT 1 FROM cases WHERE case_id = ?", (case_id,)).fetchone() is not None


def _parse_event_time(t: str | None) -> datetime | None:
    """解析事件时间。

    Windows EVTX 是 'YYYY-MM-DD HH:MM:SS.ffffff'（可直接 fromisoformat）；
    SSH 日志没有年份，是 'MM-DD HH:MM:SS'，按固定年份解析（同一案件内只做相对比较）。
    """
    text = (t or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    try:
        return datetime.strptime(text, "%m-%d %H:%M:%S")
    except ValueError:
        return None


def _filter_conditions(case_id: str, keyword: str = "", event_id: int = 0) -> tuple[str, list]:
    """拼 WHERE 条件（全部参数化，防 SQL 注入）。"""
    conditions = ["case_id = ?"]
    params: list = [case_id]
    if keyword:
        # fields_json 里的反斜杠和引号是转义过的，关键词也按 JSON 方式转义一份再匹配
        json_keyword = json.dumps(keyword, ensure_ascii=False)[1:-1]
        conditions.append("(summary LIKE ? OR fields_json LIKE ?)")
        params += [f"%{keyword}%", f"%{json_keyword}%"]
    if event_id:
        conditions.append("event_id = ?")
        params.append(event_id)
    return " WHERE " + " AND ".join(conditions), params


def _tactic_index(tactics: list) -> dict[str, dict]:
    """给每个战术建立"各种写法 -> 战术对象"的索引（英文名、中文名、ID、别名）。"""
    index: dict[str, dict] = {}
    for tactic in tactics:
        if not isinstance(tactic, dict):
            continue
        names = [tactic.get("id", ""), tactic.get("name", ""), tactic.get("name_zh", "")]
        names += list(tactic.get("aliases") or [])
        for name in names:
            key = re.sub(r"[\s_\-]+", "", str(name).strip().lower())
            if key:
                index.setdefault(key, tactic)
    return index


# ---------------------------------------------------------------------------
# 工具 4：看某条事件前后一段时间内发生了什么（还原攻击过程）
# ---------------------------------------------------------------------------
def get_event_context(uid: str, window_seconds: int = 60) -> str:
    """查看某条事件前后一段时间内、同一案件里还发生了什么，用于还原攻击过程、串联事件链。先 search_events 找到可疑事件，再用它看前后文。

    Args:
        uid: 基准事件编号，如 "E02102"。
        window_seconds: 前后各看多少秒，默认 60。想看得更窄就调小，想看得更全就调大。
    """
    uid = (uid or "").strip()
    con = connect_readonly()
    anchor = con.execute("SELECT uid, case_id, time FROM events WHERE uid = ?", (uid,)).fetchone()
    if anchor is None:
        con.close()
        return f"没有 uid 为 {uid} 的事件。uid 的格式是 E 加 5 位数字，如 E00042。"
    try:
        window = max(0, int(window_seconds))
    except (TypeError, ValueError):
        window = 60
    anchor_time = _parse_event_time(anchor["time"])
    if anchor_time is None:
        con.close()
        return f"事件 {uid} 的时间格式无法解析：{anchor['time']!r}，无法计算时间窗。"

    rows = con.execute(
        "SELECT uid, case_id, time, host, summary FROM events WHERE case_id = ? ORDER BY time, uid",
        (anchor["case_id"],),
    ).fetchall()
    con.close()

    lo = anchor_time - timedelta(seconds=window)
    hi = anchor_time + timedelta(seconds=window)
    picked = []
    for row in rows:
        moment = _parse_event_time(row["time"])
        if moment is not None and lo <= moment <= hi:
            picked.append((moment, row))
    picked.sort(key=lambda item: (item[0], item[1]["uid"]))

    total = len(picked)
    shown = picked[: config.MAX_ROWS]
    lines = [
        f"以 {anchor['uid']}（{_short_time(anchor['time'])}）为基准，案件 {anchor['case_id']} 中"
        f"前后 {window} 秒内共 {total} 条事件，显示第 1-{len(shown)} 条。"
        f"格式：uid | 案件 | 时间 | 主机 | 摘要"
    ]
    for _, row in shown:
        lines.append(
            f"{row['uid']} | {row['case_id']} | {_short_time(row['time'])} | {row['host']} | {row['summary']}"
        )
    rest = total - len(shown)
    if rest > 0:
        lines.append(f"……还有 {rest} 条没显示。可以把 window_seconds 调小，或先用 count_events 看全貌。")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 工具 5：分组统计（回答"哪个 IP 最活跃""哪类事件最多"）
# ---------------------------------------------------------------------------
def count_events(case_id: str, group_by: str = "event_id", keyword: str = "", event_id: int = 0) -> str:
    """统计某个案件的事件数并分组排名，回答"哪个最活跃/最多"这类需要计数的问题。一次调用直接给出排名，不用一页页翻 search_events。

    Args:
        case_id: 案件编号，如 "case_010"。
        group_by: 分组方式，可选 "event_id"（按 Windows EventID）、"host"（按主机）、"channel"（按日志通道）、"ip"（按来源 IP）、"user"（按用户名）；默认 "event_id"。
        keyword: 只看摘要或字段里含该关键词的事件（不区分大小写），如 "Failed password"；留空表示不过滤。
        event_id: 只看某个 Windows EventID；填 0 表示不按 EventID 过滤。
    """
    case_id = (case_id or "").strip()
    keyword = (keyword or "").strip()
    try:
        event_id = int(event_id or 0)
    except (TypeError, ValueError):
        return f"event_id 必须是整数（Windows EventID），收到的是 {event_id!r}；填 0 表示不过滤。"
    if not case_id:
        return "请提供 case_id（如 case_010）。可以先用 list_cases 查看有哪些案件。"
    group = (group_by or "").strip().lower()
    if group not in GROUP_LABELS:
        return (
            f"不支持按 \"{group_by}\" 统计。group_by 只能选："
            f"{' / '.join(GROUP_LABELS)}（默认 event_id）。"
        )

    con = connect_readonly()
    if not _case_exists(con, case_id):
        con.close()
        return f"没有案件 {case_id}。请先用 list_cases 查看有哪些案件。"
    where, params = _filter_conditions(case_id, keyword, event_id)

    if group in SQL_GROUP_COLUMNS:
        col = SQL_GROUP_COLUMNS[group]
        rows = con.execute(
            f"SELECT {col} AS value, COUNT(*) AS n FROM events {where} "
            f"GROUP BY {col} ORDER BY n DESC, value ASC",
            params,
        ).fetchall()
        items = [((row["value"] if row["value"] is not None else "（无）"), int(row["n"])) for row in rows]
        total = sum(n for _, n in items)
    else:
        rows = con.execute(f"SELECT fields_json FROM events {where}", params).fetchall()
        keys = JSON_GROUP_KEYS[group]
        counter: Counter = Counter()
        for row in rows:
            fields = json.loads(row["fields_json"] or "{}")
            value = ""
            for key in keys:
                candidate = fields.get(key)
                if candidate not in (None, "", "-"):
                    value = str(candidate).strip()
                    break
            counter[value or "（未记录）"] += 1
        items = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
        total = len(rows)
    con.close()

    filter_parts = []
    if keyword:
        filter_parts.append(f"keyword={keyword!r}")
    if event_id:
        filter_parts.append(f"event_id={event_id}")
    filter_text = f"，过滤条件：{'，'.join(filter_parts)}" if filter_parts else ""
    if total == 0:
        return "没有找到符合条件的事件。可以换个关键词，或去掉一些筛选条件。"

    shown = items[: config.MAX_ROWS]
    lines = [
        f"统计 {case_id} 共 {total} 条事件{filter_text}，按 {GROUP_LABELS[group]}（{group}）分组："
        f"共 {len(items)} 个取值，按次数从高到低显示前 {len(shown)} 个。格式：取值 | 次数 | 占比"
    ]
    for value, n in shown:
        lines.append(f"{value} | {n} | {n / total * 100:.1f}%")
    rest = len(items) - len(shown)
    if rest > 0:
        lines.append(f"……还有 {rest} 个分组没显示。可加更具体的 keyword 或 event_id 收窄范围。")
    if group == "event_id" and len(items) == 1 and items[0][0] == "（无）":
        lines.append("提示：该案件是 Linux sshd 日志，事件没有 EventID，可改用 group_by=\"ip\" 或 \"user\" 统计。")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 工具 6：查 ATT&CK 战术的通用说明（不是查某个案件的答案）
# ---------------------------------------------------------------------------
def _format_tactic(tactic: dict) -> str:
    lines = [f"战术：{tactic.get('name', '?')}（{tactic.get('name_zh', '?')}，{tactic.get('id', '')}）"]
    if tactic.get("description"):
        lines.append(f"说明：{tactic['description']}")
    for field, label in (
        ("common_techniques", "常见技术"),
        ("log_signs", "典型日志迹象"),
        ("common_false_positives", "常见误报"),
    ):
        values = tactic.get(field) or []
        if isinstance(values, str):
            values = [values]
        if values:
            lines.append(f"{label}：")
            lines.extend(f"  - {value}" for value in values)
    return "\n".join(lines)


def lookup_tactic(name: str) -> str:
    """查询某个 ATT&CK 战术的中文说明、常见技术、典型日志迹象和常见误报。用于判断案件属于哪种战术时查依据；只给通用知识，不会告诉你某个案件的答案。

    Args:
        name: 战术名，英文或中文都行，如 "Credential Access"、"凭据访问"；留空则列出全部可选战术。
    """
    if not TACTICS_FILE.exists():
        return f"找不到战术说明数据文件 data/{TACTICS_FILE.name}，请先补齐该文件。"
    try:
        data = json.loads(TACTICS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return f"读取战术说明数据失败：{type(exc).__name__}: {exc}"
    tactics = data.get("tactics") if isinstance(data, dict) else data
    if not isinstance(tactics, list) or not tactics:
        return "战术说明数据格式不对：顶层应为战术列表，或包含 tactics 列表的对象。"

    index = _tactic_index(tactics)
    query = (name or "").strip()
    names_text = "、".join(
        f"{t.get('name', '?')}（{t.get('name_zh', '?')}）" for t in tactics if isinstance(t, dict)
    )
    if not query:
        return f"请提供战术名（英文或中文均可）。可用战术：{names_text}"

    key = re.sub(r"[\s_\-]+", "", query.lower())
    tactic = index.get(key)
    if tactic is None:
        # 也允许只给出英文名的一部分（如 "Credential"）
        matches = [
            t for t in tactics if isinstance(t, dict)
            and (query.lower() in str(t.get("name", "")).lower() or query in str(t.get("name_zh", "")))
        ]
        if len(matches) == 1:
            tactic = matches[0]
    if tactic is None:
        return f"没有找到战术 \"{query}\"。可用战术：{names_text}"
    return _format_tactic(tactic)


def extra_tools() -> list[FunctionTool]:
    """把 3 个补充工具包装成 AgentScope 工具（全部只读，权限系统自动放行）。"""
    return [
        FunctionTool(get_event_context, is_read_only=True),
        FunctionTool(count_events, is_read_only=True),
        FunctionTool(lookup_tactic, is_read_only=True),
    ]
