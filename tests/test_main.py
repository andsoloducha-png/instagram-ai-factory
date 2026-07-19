"""Tests for the command-line entry point."""

import pytest

from instagram_ai_factory.main import READY_MESSAGE, main


def test_main_prints_ready_message(capsys: pytest.CaptureFixture[str]) -> None:
    """The CLI should confirm that the MVP environment is ready."""
    exit_code = main([])

    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out == f"{READY_MESSAGE}\n"
