"""LiteLLM gateway. Provider/model identifiers come only from deployment settings."""

import asyncio
import os
from time import monotonic


def units(text):
    return len(text.encode("utf-16-le")) // 2


def pages(text, suffix):
    budget = 2000 - units(suffix)
    if budget < 2:
        raise ValueError
    result = []
    while text:
        size = cut = 0
        for ch in text:
            size += 1 + (ord(ch) > 65535)
            if size > budget:
                break
            cut += 1
        if cut < len(text):
            for separator in ("\n\n", "\n", " "):
                index = text.rfind(separator, 0, cut)
                if index > 0:
                    cut = index + len(separator)
                    break
        result.append(text[:cut] + suffix)
        text = text[cut:]
    return result


def library():
    os.environ["LITELLM_OFFLINE_MODE"] = "true"
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    import litellm

    litellm.suppress_debug_info = True
    litellm.telemetry = False
    return litellm


async def complete(settings, alias, messages, preview=None):
    sdk = await asyncio.to_thread(library)
    kwargs = {
        "model": settings.models[alias],
        "messages": messages,
        "stream": True,
        "num_retries": 0,
        "timeout": 90,
        "max_tokens": 4096,
    }
    if alias == "Ollama":
        kwargs["api_base"] = settings.ollama_url
    if alias in ("OpenAI", "DeepSeek"):
        kwargs["stream_options"] = {"include_usage": True}
    start = last = monotonic()
    text = ""
    tokens = None
    async with asyncio.timeout(120):
        stream = await sdk.acompletion(**kwargs)
        try:
            async for chunk in stream:
                if usage := getattr(chunk, "usage", None):
                    tokens = usage.total_tokens
                if chunk.choices:
                    text += chunk.choices[0].delta.content or ""
                if len(text) > 40000:
                    raise ValueError
                if preview and text and monotonic() - last >= 1.5:
                    await preview(text)
                    last = monotonic()
        finally:
            if close := getattr(stream, "aclose", None):
                await close()
    if not text.strip():
        raise ValueError
    if tokens is None:
        try:
            count = await asyncio.to_thread(
                sdk.token_counter,
                model=settings.models[alias],
                messages=[*messages, {"role": "assistant", "content": text}],
            )
        except Exception:
            count = max(1, len(text.encode()) // 4)
        tokens = f"~{count}"
    return dict(text=text, model=alias, tokens=tokens, seconds=round(monotonic() - start, 1))
