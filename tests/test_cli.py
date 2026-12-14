import os
import sys

import pytest

from echobrain import __main__ as cli


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "environ", {})
    monkeypatch.setattr(sys, "argv", ["echobrain", "--check-config"])
    monkeypatch.setattr(cli.logging, "disable", lambda level: None)
    monkeypatch.setattr(cli, "application", lambda settings: pytest.fail("unexpected startup"))
    return tmp_path / ".env"


def test_check_config_offline(config, capsys):
    config.write_text("DISCORD_TOKEN=private-token\nENABLE_AI=true\nAI_MODEL=bad\n")
    os.environ["AI_MODEL"] = "Ollama"
    cli.main()
    output = capsys.readouterr()
    assert "Configuration OK" in output.out and "private-token" not in output.out
    assert not output.err and not (config.parent / "data").exists()


@pytest.mark.parametrize(
    ("settings", "field"),
    [
        ("DISCORD_TOKEN=", "DISCORD_TOKEN"),
        ("DEFAULT_LOCALE=bad", "DEFAULT_LOCALE"),
        ("ENABLE_AI=bad", "ENABLE_AI"),
        ("ENABLE_AI=true", "AI_MODEL"),
        ("ENABLE_IMAGE=true", "GEMINI_API_KEY"),
        ("ENABLE_KNOWLEDGE=true\nINBOX_CHANNEL_ID=123", "INBOX_GUILD_ID"),
        ("DOTMAIL_ENABLED=true\nGPT_APP_PASSWORD=private-password", "GPT_EMAIL"),
        ("DEV_BRIDGE_ENABLED=true", "OWNER_DISCORD_ID"),
    ],
)
def test_check_config_reports_field_without_values(config, settings, field, capsys):
    config.write_text(f"DISCORD_TOKEN=private-token\n{settings}\n")
    with pytest.raises(SystemExit, match=field) as exc:
        cli.main()
    output = capsys.readouterr()
    assert "private-" not in str(exc.value) + output.out + output.err
    assert not (config.parent / "data").exists()


def test_startup_hides_unexpected_errors(config, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["echobrain"])

    async def fail(token, settings):
        raise ValueError(token)

    monkeypatch.setattr(cli, "serve", fail)
    config.write_text("DISCORD_TOKEN=private-token\n")
    with pytest.raises(SystemExit, match="Could not start") as exc:
        cli.main()
    assert "private-token" not in str(exc.value)
