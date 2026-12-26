import json
import subprocess
import sys


def test_prompt_library_is_versioned_and_golden_set_passes() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/prompt_regression.py"],
        check=True,
        capture_output=True,
        text=True,
    )
    result = json.loads(completed.stdout)

    assert result["prompt"] == "ticket-summary"
    assert result["version"] == "1.0.0"
    assert result["accuracy"] == 1.0
    assert result["cost_usd"] == 0.0
