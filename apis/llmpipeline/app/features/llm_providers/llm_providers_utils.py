import json
import os
import base64
from typing import Optional, Union

from app.utils.errors import MAX_ERROR_MESSAGE_CHARS, one_line

def extract_json_from_llm_response(text: str):
    """
    Extracts the first valid JSON object/array from the given text.
    Returns the parsed JSON object (dict/list).
    If JSON is not found, returns a structured fallback object with the raw text and error.
    """
    error_message = "LLM did not return valid JSON in the output."

    def _json_fallback(raw_text: str):
        return {
            "raw_text": raw_text,
            "error": error_message,
        }

    if text is None:
        return _json_fallback("")

    # Remove code block markers if present
    text = text.strip()
    if text.startswith('```json'):
        text = text[len('```json'):].strip()
    if text.startswith('```'):
        text = text[len('```'):].strip()
    if text.endswith('```'):
        text = text[:-3].strip()

    if not text:
        return _json_fallback("")

    # Try to decode JSON from the first object/array start token found in the text.
    decoder = json.JSONDecoder()
    for i, char in enumerate(text):
        if char not in ("{", "["):
            continue
        try:
            parsed_json, _ = decoder.raw_decode(text[i:])
            return parsed_json
        except json.JSONDecodeError:
            continue

    return _json_fallback(text)


def _file_input_filename(file_input: Union[str, dict], default: str = "file") -> str:
    """Extract a sensible filename from a file input."""
    if isinstance(file_input, str):
        if file_input.startswith("data:"):
            return default
        return os.path.basename(file_input.split("?")[0]) or default

    data = file_input
    if hasattr(data, "model_dump"):
        data = data.model_dump()

    if isinstance(data, dict):
        return data.get("filename") or data.get("mime_type", "").replace("/", ".") or default

    return default


def _readable_error_message(response) -> str | None:
    error_obj = getattr(response, "content", None)
    if not error_obj:
        return None
    if isinstance(error_obj, (str, bytes)):
        error_obj = json.loads(error_obj)
    if not isinstance(error_obj, dict):
        return None
    error = error_obj.get("error")
    candidates = (
        error.get("message") if isinstance(error, dict) else None,
        error if isinstance(error, str) else None,
        error_obj.get("message"),
        error_obj.get("detail"),
    )
    return next(
        (
            value
            for value in candidates
            if isinstance(value, str) and value.strip() and len(value) <= MAX_ERROR_MESSAGE_CHARS
        ),
        None,
    )


def extract_error_message(exception) -> str:
    """
    Extracts the most descriptive error message from an exception.

    Returns a short readable provider message, or a generic message with the
    HTTP status code so raw response bodies are not echoed.
    """
    response = getattr(exception, "response", None)
    if response is None:
        return one_line(str(exception))
    status_code = getattr(exception, "status_code", None)
    if status_code is None:
        status_code = getattr(response, "status_code", None)
    if isinstance(status_code, int) and 300 <= status_code < 400:
        return f"Error code: {status_code}"
    try:
        message = _readable_error_message(response)
    except Exception:
        message = None
    if message:
        return one_line(message)
    if isinstance(status_code, int):
        return f"Error code: {status_code}"
    return one_line(str(exception))