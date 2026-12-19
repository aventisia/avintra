from __future__ import annotations

import pytest

from app.features.litellm.core.provider_registry import normalize_provider


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("AzureAi", "azure_ai"),
        ("azure_ai", "azure_ai"),
        ("azure-ai", "azure_ai"),
        ("AZURE_AI", "azure_ai"),
        ("AwsPolly", "aws_polly"),
        ("aws_polly", "aws_polly"),
        ("VertexAi", "vertex_ai"),
        ("vertex_ai", "vertex_ai"),
        ("Vertex", "vertex_ai"),
        ("A2aAgent", "a2a_agent"),
        ("a2a_agent", "a2a_agent"),
        ("AmazonNova", "bedrock"),
        ("amazon_nova", "bedrock"),
        ("NanoGpt", "nano-gpt"),
        ("nano-gpt", "nano-gpt"),
        ("Gemini", "gemini"),
        ("Google", "gemini"),
        ("googlegemini", "gemini"),
        ("OllamaCloud", "ollamacloud"),
        ("ollamacloud", "ollamacloud"),
        ("TextCompletionCodestral", "text-completion-codestral"),
        ("text-completion-codestral", "text-completion-codestral"),
        ("OpenAI", "openai"),
        ("ElevenLabs", "elevenlabs"),
        ("Ollama", "ollama"),
    ],
)
def test_normalize_provider_resolves_pascalcase_and_multiword_names(raw, expected):
    assert normalize_provider(raw) == expected


def test_normalize_provider_falls_back_to_compacted_lowercase_for_unknown_names():
    assert normalize_provider("SomeCustomProvider") == "somecustomprovider"
    assert normalize_provider("  My Provider  ") == "my provider"
