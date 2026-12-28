import os
import time
import requests
from dotenv import load_dotenv
load_dotenv()
API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3.5-lightning:free")
def call_llm(
    messages,
    model=None,
    temperature=0.2,
    max_tokens=2048,
    timeout=120,
    max_retries=4,
):
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("Missing OPENROUTER_API_KEY in environment or .env")
    chosen_model = model or DEFAULT_MODEL
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": chosen_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    last_error = None
    for attempt in range(max_retries):
        start = time.monotonic()
        try:
            resp = requests.post(API_URL, headers=headers, json=payload, timeout=timeout)
        except requests.RequestException as exc:
            last_error = str(exc)
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"LLM call failed after {max_retries} attempts: {last_error}")

        latency_ms = int((time.monotonic() - start) * 1000)

        if resp.status_code == 429 or resp.status_code >= 500:
            last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
            # Stop immediately on hard daily free-tier caps instead of sleeping through retries.
            if resp.status_code == 429 and "per-day" in resp.text:
                raise RuntimeError(f"LLM call failed: {last_error}")
            if attempt < max_retries - 1:
                retry_after = resp.headers.get("Retry-After")
                wait_s = int(retry_after) if (retry_after and retry_after.isdigit()) else (2 ** attempt)
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"LLM call failed after {max_retries} attempts: {last_error}")

        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")

        data = resp.json()

        # Sometimes the API returns a 200 OK with an error message in the JSON body.
        if "error" in data:
            last_error = f"API error: {data['error']}"
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"LLM call failed after {max_retries} attempts: {last_error}")

        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"Empty choices in response: {data}")

        # Reasoning models can return content=None if max_tokens is exhausted while thinking.
        text = choices[0].get("message", {}).get("content") or ""
        usage = data.get("usage") or {}

        return {
            "text": text,
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
            "latency_ms": latency_ms,
            "model": data.get("model", chosen_model),
        }

    raise RuntimeError(f"LLM call failed after {max_retries} attempts: {last_error}")


if __name__ == "__main__":
    res = call_llm([{"role": "user", "content": "Reply with the single word: ok"}])
    print(res)