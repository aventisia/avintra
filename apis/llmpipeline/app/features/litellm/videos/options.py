# Per-model video option map for the launch families, plus the aspect
# ratio/quality to WxH size mapping the LiteLLM video calls expect.
from __future__ import annotations

_OPTIONS_BY_MODEL: dict[str, dict[str, object]] = {
    "sora2": {"durations": ["4", "8", "12"], "shapes": ["landscape", "portrait"], "qualities": ["720p", "1080p"], "supports_start_image": True},
    "veo31": {"durations": ["4", "6", "8"], "shapes": ["landscape", "portrait"], "qualities": ["720p", "1080p"], "supports_start_image": True},
}

# Generic allowlist for models outside the map: the provider decides support.
_GENERIC_SHAPES = ("landscape", "portrait")
_GENERIC_QUALITIES = ("720p", "1080p")
_GENERIC_DURATION_MIN = 1
_GENERIC_DURATION_MAX = 60

# IMPORTANT NOTE: LiteLLM video `size` is a WxH resolution (e.g. "1280x720");
# Veo derives aspect ratio and resolution from it, so aspect + quality collapse
# to one concrete size here instead of travelling as "landscape-720p".
_VIDEO_SIZE_BY_SHAPE_QUALITY: dict[tuple[str, str], str] = {
    ("landscape", "720p"): "1280x720",
    ("landscape", "1080p"): "1920x1080",
    ("portrait", "720p"): "720x1280",
    ("portrait", "1080p"): "1080x1920",
}
_VIDEO_SIZE_BY_SHAPE = {"landscape": "1280x720", "portrait": "720x1280"}
_VIDEO_SIZE_BY_QUALITY = {"720p": "1280x720", "1080p": "1920x1080"}


def _normalize_model(model: str) -> str:
    # IMPORTANT NOTE: tenant catalog ids vary ("Sora 2", "openai/sora-2",
    # "sora-2-2025"); strip to alphanumerics so spaced/prefixed ids still match.
    return "".join(ch for ch in (model or "").lower() if ch.isalnum())


def options_for(provider: str, model: str) -> dict[str, object]:
    needle = _normalize_model(model)
    for key, value in _OPTIONS_BY_MODEL.items():
        if key in needle:
            return dict(value)
    return {"durations": [], "shapes": [], "qualities": [], "supports_start_image": True}


def validate_options(model: str, duration: str | int | None, shape: str | None, quality: str | None) -> None:
    from fastapi import HTTPException

    duration_text = "" if duration is None else str(duration).strip()
    if duration_text.lower() == "auto":
        duration_text = ""
    shape_text = (shape or "").strip().lower()
    if shape_text == "auto":
        shape_text = ""
    quality_text = (quality or "").strip().lower()
    if quality_text == "auto":
        quality_text = ""

    opts = options_for("", model)
    if opts["durations"] or opts["shapes"] or opts["qualities"]:
        if duration_text and duration_text not in opts["durations"]:  # type: ignore[operator]
            raise HTTPException(status_code=400, detail=f"Unsupported duration '{duration_text}' for model '{model}'.")
        if shape_text and shape_text not in opts["shapes"]:  # type: ignore[operator]
            raise HTTPException(status_code=400, detail=f"Unsupported aspect ratio '{shape_text}' for model '{model}'.")
        if quality_text and quality_text not in opts["qualities"]:  # type: ignore[operator]
            raise HTTPException(status_code=400, detail=f"Unsupported quality '{quality_text}' for model '{model}'.")
        return
    if duration_text:
        try:
            seconds = int(duration_text)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Duration '{duration_text}' must be a whole number of seconds.")
        if not (_GENERIC_DURATION_MIN <= seconds <= _GENERIC_DURATION_MAX):
            raise HTTPException(status_code=400, detail=f"Duration '{duration_text}' must be between {_GENERIC_DURATION_MIN} and {_GENERIC_DURATION_MAX} seconds.")
    if shape_text and shape_text not in _GENERIC_SHAPES:
        raise HTTPException(status_code=400, detail=f"Aspect ratio '{shape_text}' is not supported. Use landscape or portrait.")
    if quality_text and quality_text not in _GENERIC_QUALITIES:
        raise HTTPException(status_code=400, detail=f"Quality '{quality_text}' is not supported. Use 720p or 1080p.")


def resolve_size(shape: str | None, quality: str | None) -> str | None:
    """Map aspect ratio + quality to the WxH size LiteLLM video calls expect."""
    shape_text = (shape or "").strip().lower()
    quality_text = (quality or "").strip().lower()
    if shape_text and quality_text:
        hit = _VIDEO_SIZE_BY_SHAPE_QUALITY.get((shape_text, quality_text))
        if hit:
            return hit
    if shape_text in _VIDEO_SIZE_BY_SHAPE:
        return _VIDEO_SIZE_BY_SHAPE[shape_text]
    if quality_text in _VIDEO_SIZE_BY_QUALITY:
        return _VIDEO_SIZE_BY_QUALITY[quality_text]
    return None
