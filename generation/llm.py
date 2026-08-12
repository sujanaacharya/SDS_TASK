"""LLM provider dispatch — a config-driven `if/else`, not a general multi-provider framework.

See docs/01-architecture.md "9. Generation": both Groq and Gemini keys are available for this
project, and neither is hardcoded as *the* provider — `llm_provider` in config picks one. There is
no auto-detection, fallback chain, or retry-across-providers; that would be speculative complexity
this project doesn't need.
"""

from __future__ import annotations

from config import Settings

_DEFAULT_MODELS = {
    "groq": "llama-3.3-70b-versatile",
    "gemini": "gemini-2.5-flash",
}


def complete(prompt: str, settings: Settings) -> str:
    """Send `prompt` to the configured LLM provider and return the plain-text response."""
    model = settings.llm_model or _DEFAULT_MODELS[settings.llm_provider]
    if settings.llm_provider == "groq":
        return _complete_groq(prompt, model, settings)
    return _complete_gemini(prompt, model, settings)


def _complete_groq(prompt: str, model: str, settings: Settings) -> str:
    from groq import Groq

    if not settings.groq_api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Add it to a .env file in the repo root — see README.md."
        )
    client = Groq(api_key=settings.groq_api_key)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    return response.choices[0].message.content


def _complete_gemini(prompt: str, model: str, settings: Settings) -> str:
    from google import genai

    if not settings.gemini_api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to a .env file in the repo root — see README.md."
        )
    client = genai.Client(api_key=settings.gemini_api_key)
    response = client.models.generate_content(model=model, contents=prompt)
    return response.text
