"""第三方平台/中转 API 的兼容处理。

部分平台的上游不接受 role="tool" 消息里的 name 字段（AgentScope 默认的
DeepSeekChatFormatter 会给每条 tool 消息带上 name），导致工具调用后的
第二轮请求报 HTTP 422"字段不受支持或格式错误"。这里只在使用自定义
base_url 时启用兼容 formatter，去掉这个可选字段；DeepSeek 官方接口不受影响。
"""

from agentscope.formatter import DeepSeekChatFormatter


class CompatDeepSeekChatFormatter(DeepSeekChatFormatter):
    """去掉 tool 消息里的 name 字段，其余格式与 DeepSeekChatFormatter 一致。"""

    async def format(self, msgs):
        messages = await super().format(msgs)
        for message in messages:
            if message.get("role") == "tool":
                message.pop("name", None)
        return messages
