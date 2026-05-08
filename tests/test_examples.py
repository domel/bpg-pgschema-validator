from __future__ import annotations

import subprocess
import sys
from pathlib import Path

EXAMPLES = Path("examples")
SCHEMA = EXAMPLES / "schema.pg-schema"


def _run_validator(data: Path) -> subprocess.CompletedProcess[str]:
    env = {"PYTHONPATH": str(Path.cwd() / "src")}
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "bpg_pgs_validator",
            "--schema",
            str(SCHEMA),
            "--data",
            str(data),
        ],
        check=False,
        env=env,
        text=True,
        capture_output=True,
    )


def test_valid_example_directory_passes() -> None:
    result = _run_validator(EXAMPLES / "bpg" / "valid")

    assert result.returncode == 0
    assert "Validation result: valid" in result.stdout


def test_invalid_example_directories_fail() -> None:
    for path in sorted((EXAMPLES / "bpg").glob("invalid_*")):
        result = _run_validator(path)

        assert result.returncode == 1, path
        assert "Validation result: invalid" in result.stdout


def test_valid_example_container_passes() -> None:
    result = _run_validator(EXAMPLES / "containers" / "valid.bpg")

    assert result.returncode == 0
    assert "Validation result: valid" in result.stdout


def test_invalid_example_containers_fail() -> None:
    for path in sorted((EXAMPLES / "containers").glob("invalid_*.bpg")):
        result = _run_validator(path)

        assert result.returncode == 1, path
        assert "Validation result: invalid" in result.stdout
