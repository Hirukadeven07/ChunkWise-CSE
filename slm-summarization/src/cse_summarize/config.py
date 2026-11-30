"""Load and check the YAML config for a summarisation run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


class ConfigError(ValueError):
    """The config file is missing, malformed or has an invalid value."""


@dataclass(frozen=True)
class OllamaSettings:
    """Where Ollama runs and which model it serves."""

    host: str = "http://127.0.0.1:11434"
    model: str = "qwen3:4b-instruct"
    timeout_s: int = 600
    num_ctx: int = 8192


@dataclass(frozen=True)
class ChunkingSettings:
    """How big each piece of the report is when it goes to the model."""

    target_tokens: int = 700
    overlap_tokens: int = 80


@dataclass(frozen=True)
class GenerationSettings:
    """How the model writes its answers."""

    temperature: float = 0.1
    max_retries: int = 2
    max_answer_tokens: int = 400


@dataclass(frozen=True)
class Config:
    """Settings for one summarisation run."""

    input_dir: Path
    output_dir: Path
    ollama: OllamaSettings = field(default_factory=OllamaSettings)
    chunking: ChunkingSettings = field(default_factory=ChunkingSettings)
    generation: GenerationSettings = field(default_factory=GenerationSettings)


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

    # Resolving from the config's folder (not the current folder) means the same
    # config works whether the command is run from the repo root or from Colab.
    base = path.resolve().parent
    config = Config(
        input_dir=_path(raw, "input_dir", base),
        output_dir=_path(raw, "output_dir", base),
        ollama=OllamaSettings(**_section(raw, "ollama", OllamaSettings)),
        chunking=ChunkingSettings(**_section(raw, "chunking", ChunkingSettings)),
        generation=GenerationSettings(**_section(raw, "generation", GenerationSettings)),
    )
    _check(config)
    return config


def _path(raw: dict, key: str, base: Path) -> Path:
    value = raw.get(key)
    if not value:
        raise ConfigError(f"'{key}' is required")
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else (base / path).resolve()


def _section(raw: dict, key: str, cls: type) -> dict:
    """Return one settings block, refusing unknown keys so a typo is not silently ignored."""
    section = raw.get(key) or {}
    if not isinstance(section, dict):
        raise ConfigError(f"'{key}' must be a mapping of settings")
    known = set(cls.__dataclass_fields__)
    unknown = sorted(set(section) - known)
    if unknown:
        raise ConfigError(f"unknown setting(s) in '{key}': {', '.join(unknown)}")
    return section


def _check(config: Config) -> None:
    """Catch values that would only fail later, half-way through a long run."""
    if not str(config.ollama.model).strip():
        raise ConfigError("'ollama.model' must not be empty")
    if config.ollama.timeout_s <= 0 or config.ollama.num_ctx <= 0:
        raise ConfigError("'ollama.timeout_s' and 'ollama.num_ctx' must be positive")
    chunking = config.chunking
    if chunking.target_tokens <= 0:
        raise ConfigError("'chunking.target_tokens' must be positive")
    if not 0 <= chunking.overlap_tokens < chunking.target_tokens:
        raise ConfigError("'chunking.overlap_tokens' must be at least 0 and smaller than target_tokens")
    if chunking.target_tokens >= config.ollama.num_ctx:
        raise ConfigError("'chunking.target_tokens' must be smaller than 'ollama.num_ctx'")
    if not 0 <= config.generation.temperature <= 2:
        raise ConfigError("'generation.temperature' must be between 0 and 2")
    if config.generation.max_retries < 0:
        raise ConfigError("'generation.max_retries' must be 0 or more")
    if not 0 < config.generation.max_answer_tokens < config.ollama.num_ctx:
        raise ConfigError("'generation.max_answer_tokens' must be positive and smaller than 'ollama.num_ctx'")
