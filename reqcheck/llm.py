"""The ONLY file that talks to Gemini.

Every other module just calls  llm.generate_json(system, prompt)  and gets back
normal Python data (dicts/lists). To switch AI provider later, only this file changes.
"""
from __future__ import annotations

import json
import re
import time

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from . import config


class LLMError(Exception):
    """Raised with a friendly message when the AI call fails."""


def parse_json(text: str):
    """Turn the model's reply into Python data, tolerating ```json fences."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
        end = max(text.rfind("}"), text.rfind("]"))
        if starts and end > min(starts):
            return json.loads(text[min(starts): end + 1])
        raise


def _friendly(exc: genai_errors.APIError) -> str:
    code = getattr(exc, "code", None)
    message = str(exc)
    if code in (400, 401, 403) and "key" in message.lower():
        return "Gemini rejected the API key. Check GEMINI_API_KEY in the server .env file."
    if code == 404:
        return ("Gemini model not found. Change GEMINI_MODEL in the server .env file "
                "to a current model name from Google AI Studio.")
    if code == 429:
        return "Gemini rate limit or quota reached. Wait a minute and try again."
    return f"Gemini API error ({code}): {message[:300]}"


class GeminiClient:
    def __init__(self, api_key: str, model: str | None = None, max_retries: int = 3):
        if not api_key:
            raise LLMError("No Gemini API key. Add GEMINI_API_KEY to the server .env file.")
        self.client = genai.Client(api_key=api_key)
        self.model = model or config.DEFAULT_MODEL
        self.max_retries = max_retries
        self.calls = 0

    def generate_vision_json(self, system: str, prompt: str, images: list[tuple[bytes, str]]):
        """Same as generate_json but sends images [(bytes, mime_type), ...] together with the prompt."""
        parts = [types.Part.from_bytes(data=data, mime_type=mime) for data, mime in images] + [prompt]
        return self._call(system, parts)

    def generate_json(self, system: str, prompt: str):
        return self._call(system, prompt)

    def _call(self, system: str, contents):
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        temperature=0.0,                      # most consistent answers
                        response_mime_type="application/json",  # ask for JSON only
                    ),
                )
                self.calls += 1
                if not response.text:
                    raise ValueError("empty response (possibly blocked by safety filters)")
                return parse_json(response.text)
            except genai_errors.APIError as exc:
                last_error = exc
                retryable = getattr(exc, "code", None) in (429, 500, 502, 503, 504)
                if retryable and attempt < self.max_retries:
                    time.sleep(2 ** attempt * 2)   # wait 4s, 8s, ... then try again
                    continue
                raise LLMError(_friendly(exc)) from exc
            except ValueError as exc:                          # bad / empty JSON
                last_error = exc
        raise LLMError(f"Gemini did not return valid JSON after {self.max_retries} tries: {last_error}")
