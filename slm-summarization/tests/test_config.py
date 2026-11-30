from pathlib import Path

import pytest

from cse_summarize.cli import main
from cse_summarize.config import ConfigError, load_config

DEFAULT = Path(__file__).resolve().parents[1] / "configs" / "default.yaml"


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_default_config_loads_with_the_chosen_model():
    config = load_config(DEFAULT)
    assert config.ollama.model == "qwen3:4b-instruct"
    assert config.chunking.target_tokens == 700
    assert config.generation.temperature <= 0.2


def test_relative_paths_are_resolved_from_the_config_folder(tmp_path):
    config = load_config(write(tmp_path, "input_dir: in\noutput_dir: out\n"))
    assert config.input_dir == (tmp_path / "in").resolve()
    assert config.output_dir == (tmp_path / "out").resolve()


def test_missing_settings_use_the_defaults(tmp_path):
    config = load_config(write(tmp_path, "input_dir: in\noutput_dir: out\n"))
    assert config.ollama.model == "qwen3:4b-instruct"
    assert config.chunking.overlap_tokens == 80


def test_model_can_be_changed_in_the_config(tmp_path):
    config = load_config(write(tmp_path, "input_dir: in\noutput_dir: out\nollama:\n  model: other:1b\n"))
    assert config.ollama.model == "other:1b"


@pytest.mark.parametrize(
    "text, message",
    [
        ("output_dir: out\n", "'input_dir' is required"),
        ("input_dir: in\noutput_dir: out\nchunking:\n  target_tokens: 0\n", "target_tokens"),
        ("input_dir: in\noutput_dir: out\nchunking:\n  overlap_tokens: 900\n", "overlap_tokens"),
        ("input_dir: in\noutput_dir: out\ngeneration:\n  temperature: 5\n", "temperature"),
        ("input_dir: in\noutput_dir: out\nollama:\n  modle: x\n", "unknown setting"),
        ("input_dir: [unclosed\n", "not valid YAML"),
    ],
)
def test_bad_configs_are_rejected_with_a_clear_message(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text))


def test_missing_config_file_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_cli_prints_the_settings(capsys):
    assert main(["config", "--config", str(DEFAULT)]) == 0
    assert "qwen3:4b-instruct" in capsys.readouterr().out


def test_cli_reports_a_bad_config(tmp_path, capsys):
    assert main(["config", "--config", str(tmp_path / "nope.yaml")]) == 2
    assert "Config error" in capsys.readouterr().err
