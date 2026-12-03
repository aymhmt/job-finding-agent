from job_agent.config import get_openai_api_key


def test_openai_key_accepts_lowercase_env_name(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("openai_api_key", "  test-key  ")

    assert get_openai_api_key() == "test-key"


def test_openai_key_prefers_standard_env_name(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "standard-key")
    monkeypatch.setenv("openai_api_key", "lowercase-key")

    assert get_openai_api_key() == "standard-key"


def test_openai_key_ignores_empty_values(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("openai_api_key", "  ")

    assert get_openai_api_key() is None
