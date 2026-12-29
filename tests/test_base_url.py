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
