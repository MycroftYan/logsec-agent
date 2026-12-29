"""思考模式开关（--thinking / DEEPSEEK_THINKING）的离线测试。"""

import config
from logsec import agent as agent_mod


def test_load_thinking_priority(monkeypatch, tmp_path):
    monkeypatch.delenv(config.THINKING_ENV, raising=False)
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    assert agent_mod.load_thinking() is None
    assert agent_mod.load_thinking("auto") is None
    assert agent_mod.load_thinking("off") is False
    assert agent_mod.load_thinking("on") is True
    monkeypatch.setenv(config.THINKING_ENV, "off")
    assert agent_mod.load_thinking() is False
    assert agent_mod.load_thinking("on") is True  # 命令行优先于环境变量


def test_dotenv_thinking_used(monkeypatch, tmp_path):
    import os

    env_file = tmp_path / ".env"
    env_file.write_text(f"{config.THINKING_ENV}=off\n", encoding="utf-8")
    monkeypatch.delenv(config.THINKING_ENV, raising=False)
    monkeypatch.setattr(config, "ENV_FILE", env_file)
    try:
        assert agent_mod.load_thinking() is False
    finally:
        os.environ.pop(config.THINKING_ENV, None)


def test_model_parameters_thinking(monkeypatch, tmp_path):
    monkeypatch.delenv(config.THINKING_ENV, raising=False)
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.delenv(config.API_BASE_URL_ENV, raising=False)
    default = agent_mod.build_model(api_key="test-only")
    assert default.parameters.thinking_enable is None
    off = agent_mod.build_model(api_key="test-only", thinking="off")
    assert off.parameters.thinking_enable is False
    on = agent_mod.build_model(api_key="test-only", thinking="on")
    assert on.parameters.thinking_enable is True
