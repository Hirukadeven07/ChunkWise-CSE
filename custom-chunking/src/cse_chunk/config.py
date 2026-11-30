"""Load and check the YAML config for a chunking run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

# The section keys Data Extraction writes to <report>.sections.json, in its order.
SECTION_KEYS = (
    "chairman_message",
    "ceo_review",
    "management_discussion",
    "risk_management",
    "corporate_governance",
    "auditor_report",
    "profit_or_loss",
    "financial_position",
    "cash_flows",
    "changes_in_equity",
    "notes",
)


class ConfigError(ValueError):
    """The config file is missing, malformed or has an invalid value."""


@dataclass(frozen=True)
class ChunkingSettings:
    """How big each chunk is."""

    target_tokens: int = 700
    min_tokens: int = 120
    max_tokens: int = 1000
    overlap_tokens: int = 80


@dataclass(frozen=True)
class ContentSettings:
    """Which kinds of block go into the chunks."""

    include_tables: bool = True
    include_picture_text: bool = True
    skip_page_furniture: bool = True


@dataclass(frozen=True)
class Config:
    """Settings for one chunking run."""

    input_dir: Path
    output_dir: Path
    sections: tuple[str, ...] = ()
    chunking: ChunkingSettings = field(default_factory=ChunkingSettings)
    content: ContentSettings = field(default_factory=ContentSettings)


def load_config(path: str | Path) -> Config:
    """Read a YAML config. Relative paths are resolved from the config file's folder."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a mapping of settings")

    unknown = sorted(set(raw) - set(Config.__dataclass_fields__))
    if unknown:
        raise ConfigError(f"unknown setting(s): {', '.join(unknown)}")

    # Resolving from the config's folder (not the current folder) means the same
    # config works whether the command is run from the repo root or from Colab.
    base = path.resolve().parent
    config = Config(
        input_dir=_path(raw, "input_dir", base),
        output_dir=_path(raw, "output_dir", base),
        sections=_sections(raw),
        chunking=ChunkingSettings(**_section(raw, "chunking", ChunkingSettings)),
        content=ContentSettings(**_section(raw, "content", ContentSettings)),
    )
    _check(config)
    return config


def _path(raw: dict, key: str, base: Path) -> Path:
    value = raw.get(key)
    if not value:
        raise ConfigError(f"'{key}' is required")
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else (base / path).resolve()


def _sections(raw: dict) -> tuple[str, ...]:
    """The section keys to chunk, checked against the keys Data Extraction writes."""
    value = raw.get("sections") or []
    if not isinstance(value, list) or not all(isinstance(key, str) for key in value):
        raise ConfigError("'sections' must be a list of section keys")
    unknown = sorted(set(value) - set(SECTION_KEYS))
    if unknown:
        raise ConfigError(f"unknown section key(s): {', '.join(unknown)}; known: {', '.join(SECTION_KEYS)}")
    # Keep the report's order and drop repeats, whatever order the config lists them in.
    return tuple(key for key in SECTION_KEYS if key in value)


def _section(raw: dict, key: str, cls: type) -> dict:
    """Return one settings block, refusing unknown keys so a typo is not silently ignored."""
    section = raw.get(key) or {}
    if not isinstance(section, dict):
        raise ConfigError(f"'{key}' must be a mapping of settings")
    unknown = sorted(set(section) - set(cls.__dataclass_fields__))
    if unknown:
        raise ConfigError(f"unknown setting(s) in '{key}': {', '.join(unknown)}")
    return section


def _check(config: Config) -> None:
    """Catch values that would only fail later, half-way through a long run."""
    c = config.chunking
    for name in ("target_tokens", "min_tokens", "max_tokens", "overlap_tokens"):
        value = getattr(c, name)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ConfigError(f"'chunking.{name}' must be a whole number")
    if c.target_tokens <= 0:
        raise ConfigError("'chunking.target_tokens' must be positive")
    if not 0 <= c.min_tokens <= c.target_tokens:
        raise ConfigError("'chunking.min_tokens' must be at least 0 and no larger than target_tokens")
    if c.max_tokens < c.target_tokens:
        raise ConfigError("'chunking.max_tokens' must be at least target_tokens")
    if not 0 <= c.overlap_tokens < c.target_tokens:
        raise ConfigError("'chunking.overlap_tokens' must be at least 0 and smaller than target_tokens")
    for name in ContentSettings.__dataclass_fields__:
        if not isinstance(getattr(config.content, name), bool):
            raise ConfigError(f"'content.{name}' must be true or false")
