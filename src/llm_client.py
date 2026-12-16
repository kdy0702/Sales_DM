"""NVIDIA NIM LLM client utilities with .env loading and markdown normalization."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Sequence

NVIDIA_NIM_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
NVIDIA_DEFAULT_MODEL: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
NVIDIA_FALLBACK_MODELS: tuple[str, ...] = (
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "meta/llama-3.3-70b-instruct",
)
NVIDIA_TIMEOUT_SECONDS: float = 25.0


def _load_dotenv_once() -> None:
    """Populate os.environ from project-root .env without overriding existing vars."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and val:
                os.environ.setdefault(key, val)
    except OSError:
        pass


_load_dotenv_once()


def get_api_key(env_name: str) -> str:
    """Resolve an API key or secret from environment variables or Streamlit secrets."""
    val = os.getenv(env_name, "").strip()
    if val:
        return val
    try:
        import streamlit as st

        if env_name in st.secrets:
            return str(st.secrets[env_name]).strip()
    except Exception:
        pass
    return ""


def strip_think_tags(text: str) -> str:
    """Remove <think>...</think> reasoning blocks emitted by reasoning models."""
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def normalize_chatbot_markdown(text: str) -> str:
    """Downgrade oversized markdown headings to bold lines for narrow chat panes."""
    normalized = re.sub(r"(?m)^\s*#{1,4}\s+(.+?)\s*$", r"**\1**", text or "")
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def is_nvidia_configured() -> bool:
    """Return True when an NVIDIA NIM API key is available."""
    return bool(get_api_key("NVIDIA_API_KEY"))


def call_nvidia_chat(
    messages: Sequence[dict[str, str]],
    temperature: float = 0.1,
    max_tokens: int = 1100,
    timeout: float = NVIDIA_TIMEOUT_SECONDS,
) -> str:
    """Call NVIDIA NIM chat completions with model fallback chain."""
    api_key = get_api_key("NVIDIA_API_KEY")
    if not api_key:
        raise RuntimeError("NVIDIA_API_KEY is not configured")

    from openai import OpenAI

    client = OpenAI(
        base_url=NVIDIA_NIM_BASE_URL,
        api_key=api_key,
        timeout=timeout,
        max_retries=0,
    )

    preferred = os.getenv("NVIDIA_MODEL", "").strip()
    candidates: list[str] = []
    for model_id in (preferred, *NVIDIA_FALLBACK_MODELS):
        if model_id and model_id not in candidates:
            candidates.append(model_id)

    last_err: Exception | None = None
    for model_id in candidates:
        try:
            kwargs: dict[str, Any] = {
                "model": model_id,
                "messages": list(messages),
                "temperature": temperature,
                "max_tokens": max_tokens,
                "timeout": timeout,
            }
            if "nemotron" in model_id.lower():
                kwargs["extra_body"] = {
                    "chat_template_kwargs": {"enable_thinking": False}
                }
            resp = client.chat.completions.create(**kwargs)
            raw = resp.choices[0].message.content or ""
            cleaned = normalize_chatbot_markdown(strip_think_tags(raw))
            if cleaned:
                return cleaned
        except Exception as exc:
            last_err = exc
            continue
    raise RuntimeError(f"NVIDIA NIM call failed: {last_err}")
