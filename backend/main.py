import json, httpx
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, List
import asyncio

app = FastAPI(title="Cyclops Backend v2")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

OLLAMA_BASE = "http://127.0.0.1:11434"


# ── Models ─────────────────────────────────────────────────────────────────────
class ChatMessage(BaseModel):
    role: str   # "user" | "assistant" | "system"
    content: str

class ChatRequest(BaseModel):
    model: Optional[str] = "llama3"
    messages: List[ChatMessage]

class AnalyzeRequest(BaseModel):
    text: str
    model: Optional[str] = "llama3"


# ── Health ─────────────────────────────────────────────────────────────────────
@app.get("/health/")
async def health():
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            r = await client.get(f"{OLLAMA_BASE}/api/tags")
            r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", [])]
            return {"status": "ok", "ollama": "connected", "models": models}
    except Exception:
        return {"status": "ok", "ollama": "disconnected", "models": []}


# ── Ollama chat (multi-turn) ───────────────────────────────────────────────────
@app.post("/chat/")
async def chat(req: ChatRequest):
    """Stream a multi-turn Ollama conversation."""
    async def stream():
        payload = {
            "model": req.model,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "stream": True,
        }
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream("POST", f"{OLLAMA_BASE}/api/chat", json=payload) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if line:
                            chunk = json.loads(line)
                            token = chunk.get("message", {}).get("content", "")
                            done  = chunk.get("done", False)
                            yield f"data: {json.dumps({'token': token, 'done': done})}\n\n"
                            if done:
                                break
        except Exception as e:
            yield f"data: {json.dumps({'token': f'[Error: {e}]', 'done': True})}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


# ── Legacy single-prompt endpoint (kept for backward compat) ───────────────────
@app.post("/analyze/")
async def analyze_text(req: AnalyzeRequest):
    """Single-turn streaming — kept for compatibility."""
    async def stream():
        payload = {"model": req.model, "prompt": req.text, "stream": True}
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream("POST", f"{OLLAMA_BASE}/api/generate", json=payload) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if line:
                            chunk = json.loads(line)
                            token = chunk.get("response", "")
                            done  = chunk.get("done", False)
                            yield f"data: {json.dumps({'token': token, 'done': done})}\n\n"
                            if done:
                                break
        except Exception as e:
            yield f"data: {json.dumps({'token': f'[Error: {e}]', 'done': True})}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)