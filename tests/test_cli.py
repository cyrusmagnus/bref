import subprocess
import sys


def test_top_level_help_lists_serp_command():
    result = subprocess.run(
        [sys.executable, "-m", "bref", "--help"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "serp" in result.stdout


def test_serp_help_works_without_api_key():
    result = subprocess.run(
        [sys.executable, "-m", "bref", "serp", "--help"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "--config" in result.stdout
