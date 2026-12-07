from pathlib import Path

import pytest

from cse_chunk.cli import main
from cse_chunk.config import STRATEGIES, ConfigError, load_config
from cse_chunk.sections import SECTION_KEYS

DEFAULT = Path(__file__).resolve().parents[1] / "configs" / "default.yaml"
PATHS = "input_dir: in\noutput_dir: out\n"


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_default_config_loads():
    config = load_config(DEFAULT)
    assert config.sections == tuple(
        key for key in SECTION_KEYS if key not in ("management_discussion", "corporate_governance")
    )
    assert config.strategy == "structure_aware"
    assert config.mongodb.uri_env == "MONGODB_URI"
    assert config.chunking.target_tokens == 700
    assert config.chunking.min_tokens <= config.chunking.target_tokens <= config.chunking.max_tokens
    assert config.content.skip_page_furniture is True


def test_relative_paths_are_resolved_from_the_config_folder(tmp_path):
    config = load_config(write(tmp_path, PATHS))
    assert config.input_dir == (tmp_path / "in").resolve()
    assert config.output_dir == (tmp_path / "out").resolve()


def test_missing_settings_use_the_defaults(tmp_path):
    config = load_config(write(tmp_path, PATHS))
    assert config.chunking.overlap_tokens == 80
    assert config.content.include_tables is True
    assert config.sections == SECTION_KEYS  # no list means every key section


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_each_strategy_can_be_chosen(tmp_path, strategy):
    assert load_config(write(tmp_path, PATHS + f"strategy: {strategy}\n")).strategy == strategy


def test_sections_keep_the_report_order_without_repeats(tmp_path):
    config = load_config(write(tmp_path, PATHS + "sections: [notes, chairman_message, notes]\n"))
    assert config.sections == ("chairman_message", "notes")


def test_section_keys_match_data_extraction():
    assert len(SECTION_KEYS) == 11
    assert SECTION_KEYS[0] == "chairman_message" and SECTION_KEYS[-1] == "notes"


@pytest.mark.parametrize(
    "text, message",
    [
        ("output_dir: out\n", "'input_dir' is required"),
        (PATHS + "chunking:\n  target_tokens: 0\n", "target_tokens"),
        (PATHS + "chunking:\n  min_tokens: 900\n", "min_tokens"),
        (PATHS + "chunking:\n  max_tokens: 500\n", "max_tokens"),
        (PATHS + "chunking:\n  overlap_tokens: 700\n", "overlap_tokens"),
        (PATHS + "chunking:\n  target_tokens: 7.5\n", "whole number"),
        (PATHS + "content:\n  include_tables: maybe\n", "true or false"),
        (PATHS + "chunking:\n  traget_tokens: 5\n", "unknown setting"),
        (PATHS + "sectons: []\n", "unknown setting"),
        (PATHS + "sections: [chairmans_message]\n", "unknown section key"),
        (PATHS + "sections: chairman_message\n", "must be a list"),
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
    out = capsys.readouterr().out
    assert "structure_aware" in out and "risk_management" in out and "~700 tokens" in out
    assert "corporate_governance" not in out and "management_discussion" not in out


def test_cli_reports_a_bad_config(tmp_path, capsys):
    assert main(["config", "--config", str(tmp_path / "nope.yaml")]) == 2
    assert "Config error" in capsys.readouterr().err
