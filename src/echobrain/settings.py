import os
import re
from dataclasses import dataclass, field
from pathlib import Path

LANGUAGES = ("zh-TW", "en-US", "ja")
FUTURE = ("ai", "image", "dotmail", "knowledge", "dev_bridge")
PROVIDERS = {
    "OpenAI": ("openai", "gpt-4o-mini", "OPENAI_API_KEY"),
    "Gemini": ("gemini", "gemini-2.5-flash", "GEMINI_API_KEY"),
    "Claude": ("anthropic", "claude-sonnet-4-5", "ANTHROPIC_API_KEY"),
    "DeepSeek": ("deepseek", "deepseek-chat", "DEEPSEEK_API_KEY"),
    "Ollama": ("ollama_chat", "llama3.2", None),
}


class ConfigurationError(ValueError):
    """User-facing configuration diagnostic. Never include environment values."""


def number(key):
    value = os.getenv(key)
    if not value:
        return None
    if not re.fullmatch(r"[1-9][0-9]{0,18}", value) or not 0 < int(value) < 2**63:
        raise ConfigurationError("Invalid " + key)
    return int(value)


def enabled(name):
    if name == "dev_bridge":
        return os.getenv("DEV_BRIDGE_ENABLED", "").lower() == "true"
    key = name.upper() + "_ENABLED"
    if key not in os.environ:
        key = "ENABLE_" + name.upper()
    flag = os.getenv(key, "false")
    if flag.lower() not in ("1", "true", "yes", "0", "false", "no", ""):
        raise ConfigurationError("Invalid feature flag " + key)
    return flag.lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class MailSettings:
    address: str
    password: str = field(repr=False)
    target: str
    smtp: str = "smtp.gmail.com"
    imap: str = "imap.gmail.com"
    subject: str = "[Dot]"

    def __post_init__(self):
        if (
            not self.password
            or self.target.lower() == self.address.lower()
            or not all(
                re.fullmatch(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", x)
                for x in (self.address, self.target)
            )
            or not all(re.fullmatch(r"[a-zA-Z0-9.-]+", x) for x in (self.smtp, self.imap))
            or not self.subject.strip()
            or not self.subject.isascii()
            or not self.subject.isprintable()
            or len(self.subject) > 60
        ):
            raise ConfigurationError(
                "Check GPT_EMAIL, GPT_APP_PASSWORD, DOT_TARGET_EMAIL, "
                "SMTP_HOST, IMAP_HOST and DOT_SUBJECT"
            )


@dataclass(frozen=True)
class Settings:
    data: Path = Path("data")
    media: Path = Path("media")
    default: str = "zh-TW"
    owner_id: int | None = field(default=None, repr=False)
    extensions: frozenset[str] = frozenset()
    model: str = "Ollama"
    models: dict[str, str] = field(default_factory=dict)
    ollama_url: str = "http://127.0.0.1:11434"
    image_model: str = "gemini-2.5-flash-image"
    gemini_key: str = field(default="", repr=False)
    inbox_guild: int | None = None
    inbox_channel: int | None = None
    mail: MailSettings | None = field(default=None, repr=False)
    workspace: Path | None = field(default=None, repr=False)
    embedding_dir: Path | None = field(default=None, repr=False)

    def __post_init__(self):
        if self.default not in LANGUAGES:
            raise ConfigurationError("Invalid DEFAULT_LOCALE")
        if self.extensions.difference(FUTURE):
            raise ConfigurationError("Unknown extension")
        if self.owner_id is not None and (
            type(self.owner_id) is not int or not 0 < self.owner_id < 2**63
        ):
            raise ConfigurationError("Invalid OWNER_DISCORD_ID")
        if self.extensions & {"dotmail", "dev_bridge"} and not self.owner_id:
            raise ConfigurationError("Missing OWNER_DISCORD_ID")
        if "dotmail" in self.extensions and not self.mail:
            raise ConfigurationError("Missing mail settings")
        if "dev_bridge" in self.extensions and not (
            self.workspace
            and self.workspace.is_absolute()
            and self.workspace.is_dir()
            and not self.workspace.is_symlink()
            and not self.workspace.is_junction()
        ):
            raise ConfigurationError("Invalid DEV_WORKSPACE")
        if "knowledge" in self.extensions and (self.inbox_channel is None) != (
            self.inbox_guild is None
        ):
            raise ConfigurationError("Provide both INBOX_GUILD_ID and INBOX_CHANNEL_ID or neither")
        if "image" in self.extensions and not (self.gemini_key and self.image_model):
            raise ConfigurationError("Check GEMINI_API_KEY and IMAGE_MODEL")
        if "ai" in self.extensions and (
            self.model not in self.models or not self.models.keys() <= PROVIDERS.keys()
        ):
            raise ConfigurationError("Select an available AI_MODEL and check its provider key")

    @classmethod
    def from_env(cls):
        flags = frozenset(n for n in FUTURE if enabled(n))
        models = {}
        if "ai" in flags:
            for alias, (provider, default, key) in PROVIDERS.items():
                if key and not os.getenv(key):
                    continue
                name = os.getenv(alias.upper() + "_MODEL") or default
                if not re.fullmatch(r"[a-zA-Z0-9_.:-]+", name):
                    raise ConfigurationError("Invalid " + alias.upper() + "_MODEL")
                models[alias] = provider + "/" + name
        mail = None
        if "dotmail" in flags:
            mail = MailSettings(
                os.getenv("GPT_EMAIL", ""),
                os.getenv("GPT_APP_PASSWORD", ""),
                os.getenv("DOT_TARGET_EMAIL", ""),
                os.getenv("SMTP_HOST", "smtp.gmail.com"),
                os.getenv("IMAP_HOST", "imap.gmail.com"),
                os.getenv("DOT_SUBJECT", "[Dot]"),
            )
        return cls(
            Path(os.getenv("DATA_DIR", "data")).absolute(),
            Path(os.getenv("MEDIA_DIR", "media")).absolute(),
            os.getenv("DEFAULT_LOCALE", "zh-TW"),
            number("OWNER_DISCORD_ID"),
            flags,
            os.getenv("AI_MODEL", ""),
            models,
            os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"),
            os.getenv("IMAGE_MODEL", "gemini-2.5-flash-image"),
            os.getenv("GEMINI_API_KEY", ""),
            number("INBOX_GUILD_ID"),
            number("INBOX_CHANNEL_ID"),
            mail,
            Path(os.environ["DEV_WORKSPACE"]) if os.getenv("DEV_WORKSPACE") else None,
            Path(os.environ["KNOWLEDGE_EMBEDDING_DIR"])
            if os.getenv("KNOWLEDGE_EMBEDDING_DIR")
            else None,
        )
