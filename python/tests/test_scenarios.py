"""The real-life scenarios of examples/scenarios.py: every check of every scenario must pass."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples"))

import scenarios  # noqa: E402


@pytest.mark.parametrize("scenario", scenarios.SCENARIOS, ids=lambda s: s.__name__)
def test_scenario(scenario):
    result = scenario()
    if result["numbers"].get("skipped"):
        pytest.skip("needs cryptography >= 48 (ML-KEM, ML-DSA)")
    failed = [text for text, passed in result["checks"] if not passed]
    assert not failed, f"{result['id']}: {failed}"
    assert len(result["checks"]) >= 4
