"""The LiteLLM model catalog is the bundled one, and live-source providers skip the catalog check.

Run from ``apis/llmpipeline``:

    venv/bin/python -m pytest tests/test_litellm_catalog_pinning.py -q
"""
from __future__ import annotations

import subprocess
import sys

import pytest
from fastapi import HTTPException

from app.features.litellm.core.provider_registry import validate_model

_PROBE = (
    "import os, json;"
    "os.environ.pop('LITELLM_LOCAL_MODEL_COST_MAP', None);"
    "import app.features.litellm;"
    "import litellm;"
    "print(json.dumps([os.environ['LITELLM_LOCAL_MODEL_COST_MAP'], litellm.model_cost == litellm.get_model_cost_map(url='')]))"
)


def test_importing_the_feature_pins_the_bundled_catalog():
    result = subprocess.run(
        [sys.executable, "-c", _PROBE], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip().splitlines()[-1] == '["True", true]'


@pytest.mark.parametrize("provider", ["openrouter", "ollama", "ollamacloud"])
def test_live_source_provider_accepts_any_enabled_model(provider):
    validate_model(provider, "vendor/not-in-any-catalog", credential_name="my-key")


def test_catalog_provider_still_rejects_a_model_outside_its_catalog():
    with pytest.raises(HTTPException) as error:
        validate_model("openai", "definitely-not-an-openai-model", credential_name="my-key")
    assert error.value.status_code == 400
