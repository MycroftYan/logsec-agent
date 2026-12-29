"""第三方平台/中转 API 地址（DEEPSEEK_BASE_URL / --base-url）的离线测试。"""

import os

import config
from logsec import agent as agent_mod


def test_default_is_official(monkeypatch, tmp_path):
    monkeypatch.delenv(config.API_BASE_URL_ENV, raising=False)
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    assert agent_mod.load_base_url() is None
    model = agent_mod.build_model(api_key="test-only")
    assert model.credential.base_url == "https://api.deepseek.com"
    # 不配置第三方地址时：默认 formatter、默认思考模式，与改动前一致
    assert type(model.formatter).__name__ == "DeepSeekChatFormatter"
    assert model.parameters.thinking_enable is None


def test_env_url_used(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.setenv(config.API_BASE_URL_ENV, "https://relay.example.com/v1/")
    assert agent_mod.load_base_url() == "https://relay.example.com/v1"
    model = agent_mod.build_model(api_key="test-only")
    assert model.credential.base_url == "https://relay.example.com/v1"


def test_cli_overrides_env(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.setenv(config.API_BASE_URL_ENV, "https://env.example.com/v1")
    assert agent_mod.load_base_url("https://cli.example.com/v2/") == "https://cli.example.com/v2"
    model = agent_mod.build_model(api_key="test-only", base_url="https://cli.example.com/v2/")
    assert model.credential.base_url == "https://cli.example.com/v2"


def test_dotenv_url_used(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(f"{config.API_BASE_URL_ENV}=https://file.example.com/v1\n", encoding="utf-8")
    monkeypatch.delenv(config.API_BASE_URL_ENV, raising=False)
    monkeypatch.setattr(config, "ENV_FILE", env_file)
    try:
        assert agent_mod.load_base_url() == "https://file.example.com/v1"
    finally:
        os.environ.pop(config.API_BASE_URL_ENV, None)


def test_custom_url_uses_compat_formatter(monkeypatch, tmp_path):
    import asyncio

    from agentscope.message import Msg, TextBlock, ToolResultBlock

    from logsec.compat import CompatDeepSeekChatFormatter

    monkeypatch.delenv(config.API_BASE_URL_ENV, raising=False)
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    official = agent_mod.build_model(api_key="test-only")
    relay = agent_mod.build_model(api_key="test-only", base_url="https://relay.example.com/v1")
    assert type(official.formatter).__name__ == "DeepSeekChatFormatter"
    assert isinstance(relay.formatter, CompatDeepSeekChatFormatter)

    msg = Msg(
        name="LogSec",
        role="assistant",
        content=[ToolResultBlock(id="call_1", name="search_events", output=[TextBlock(text="结果")], state="success")],
    )
    formatted = asyncio.run(relay.formatter.format([msg]))
    tool_messages = [m for m in formatted if m.get("role") == "tool"]
    assert tool_messages and "name" not in tool_messages[0]
    assert tool_messages[0]["tool_call_id"] == "call_1"
