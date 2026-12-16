from pathlib import Path

import pytest

from bot.cli import build_parser, main


@pytest.mark.parametrize("argv", [
    ["run", "--dry-run", "--mode", "manual"], ["bootstrap"], ["generate", "rain song"],
    ["pending"], ["approve", "--all"], ["approve", "ab12"], ["reject", "ab12"], ["digest", "--dry-run"],
])
def test_commands_parse(argv):
    assert build_parser().parse_args(argv).command == argv[0]


def test_approve_needs_target():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["approve"])


def test_bad_config_exits_2(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["--config", str(Path("missing.yaml")), "run"]) == 2
