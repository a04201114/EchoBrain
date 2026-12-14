from importlib.resources import files
from pathlib import Path

import pytest
import yaml
from dotenv import dotenv_values

from echobrain.settings import FUTURE, Settings


def test_resources():
    root = files("echobrain")
    for loc in ("ja", "en-US", "zh-TW"):
        assert root.joinpath("locales", loc + ".json").is_file()
    assert root.joinpath("storage", "migrations", "001_initial.sql").is_file()


def test_compose():
    root = Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load((root / "compose.yaml").read_text(encoding="utf-8"))
    service = cfg["services"]["echobrain"]
    assert service["user"] == "10001:10001"
    assert service["read_only"]
    assert service["volumes"] == ["./data:/data", "./media:/media:ro"]
    assert "ports" not in service and "privileged" not in service
    assert service["environment"]["DISCORD_TOKEN"] == "${DISCORD_TOKEN:-}"
    # Container paths are set in the Dockerfile and backed by the two volume mounts.
    template = dotenv_values(root / ".env.example", interpolate=False)
    assert set(service["environment"]) == set(template) - {"DATA_DIR", "MEDIA_DIR"}
    assert yaml.safe_load((root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"][
        "test"
    ]


@pytest.mark.parametrize("name", FUTURE)
def test_disabled_extensions(monkeypatch, name):
    for flag in FUTURE:
        monkeypatch.delenv("ENABLE_" + flag.upper(), raising=False)
    monkeypatch.delenv("OWNER_DISCORD_ID", raising=False)
    monkeypatch.setenv("DEFAULT_LOCALE", "ja")
    assert not Settings.from_env().extensions
    monkeypatch.setenv("ENABLE_" + name.upper(), "true")
    if name == "knowledge":
        assert Settings.from_env().extensions == {"knowledge"}
    elif name == "dev_bridge":
        assert not Settings.from_env().extensions
    else:
        with pytest.raises(ValueError):
            Settings.from_env()
