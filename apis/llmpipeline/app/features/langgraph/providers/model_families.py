import re

_GEMINI_VERSION = re.compile(r"(?:^|/)gemini-(\d+)(?:\.(\d+))?", re.IGNORECASE)
_XAI_REASONING = re.compile(r"^grok-4\.(?:3|5|6|7)(?:-|$)")
_GROK = re.compile(r"^grok")
_DEEPSEEK_R1 = re.compile(r"^deepseek-r1")
_QWEN_REASONING = re.compile(r"^(?:qwq|qwen.*thinking)")
_OPENAI_REASONING = re.compile(r"^(?:o\d|gpt-5)")


def _model_id(model: str) -> str:
    return (model or "").strip().lower()


def bare_model_id(model: str) -> str:
    return _model_id(model).rsplit("/", 1)[-1]


def gemini_version(model: str) -> tuple[int, int] | None:
    match = _GEMINI_VERSION.search(_model_id(model))
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2) or 0)


def gemini_supports_thinking(model: str) -> bool:
    version = gemini_version(model)
    return version is not None and (version[0] >= 3 or (version[0] == 2 and version[1] >= 5))


def gemini_supports_web_search(model: str) -> bool:
    version = gemini_version(model)
    return version is not None and version[0] >= 3


def xai_supports_effort(model: str) -> bool:
    return bool(_XAI_REASONING.match(bare_model_id(model)))


def xai_supports_web_search(model: str) -> bool:
    return bool(_GROK.match(bare_model_id(model)))


def openrouter_supports_effort(model: str) -> bool:
    bare = bare_model_id(model)
    return bool(
        _DEEPSEEK_R1.match(bare)
        or _QWEN_REASONING.match(bare)
        or _GROK.match(bare)
        or (_OPENAI_REASONING.match(bare) and "chat" not in bare)
        or gemini_supports_thinking(bare)
        or bare.startswith("claude")
    )
