"""
ModelRouter: model-agnostic dispatch layer for Cyclops.
Routes a prompt to Gemini, OpenAI, Claude, or local Ollama based on
the user's selected provider, normalizing the response shape across all four.
"""

import os
from typing import Optional


class ModelRouter:
    DEFAULT_MODELS = {
        "gemini": "gemini-2.0-flash",
        "openai": "gpt-4o-mini",
        "claude": "claude-sonnet-4-5",
        "ollama": "llama3",
    }

    async def generate(
        self,
        provider: str,
        prompt: str,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> dict:
        model = model_name or self.DEFAULT_MODELS[provider]

        if provider == "gemini":
            return await self._call_gemini(prompt, api_key, model)
        elif provider == "openai":
            return await self._call_openai(prompt, api_key, model)
        elif provider == "claude":
            return await self._call_claude(prompt, api_key, model)
        elif provider == "ollama":
            return await self._call_ollama(prompt, model)
        else:
            raise ValueError(f"Unknown provider: {provider}")

    async def _call_gemini(self, prompt: str, api_key: str, model: str) -> dict:
        import httpx
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            tokens = data.get("usageMetadata", {}).get("totalTokenCount", len(prompt.split()) * 2)
            return {"text": text, "tokens_used": tokens}

    async def _call_openai(self, prompt: str, api_key: str, model: str) -> dict:
        import httpx
        headers = {"Authorization": f"Bearer {api_key}"}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json={"model": model, "messages": [{"role": "user", "content": prompt}]},
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            tokens = data.get("usage", {}).get("total_tokens", len(prompt.split()) * 2)
            return {"text": text, "tokens_used": tokens}

    async def _call_claude(self, prompt: str, api_key: str, model: str) -> dict:
        import httpx
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json={"model": model, "max_tokens": 1024, "messages": [{"role": "user", "content": prompt}]},
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["content"][0]["text"]
            tokens = data.get("usage", {}).get("output_tokens", len(prompt.split()) * 2)
            return {"text": text, "tokens_used": tokens}

    async def _call_ollama(self, prompt: str, model: str) -> dict:
        import httpx
        ollama_host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{ollama_host}/api/generate",
                json={"model": model, "prompt": prompt, "stream": False},
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["response"]
            # Ollama doesn't return token counts directly in this mode; approximate.
            tokens = len(prompt.split()) + len(text.split())
            return {"text": text, "tokens_used": tokens}
