"""
Cyclops — Real-Time Browser AI Assistant
FastAPI backend that powers the Chrome extension. Routes requests to
Gemini, OpenAI, Claude, or local Ollama inference depending on user config.
"""

from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Literal
import time
import os

from providers.router import ModelRouter
from providers.usage_tracker import UsageTracker
from security.key_manager import KeyManager

app = FastAPI(
    title="Cyclops API",
    description="Backend for the Cyclops browser extension — context-aware AI assistance.",
    version="1.0.0",
)

# Chrome extensions call this from a chrome-extension:// origin, so CORS needs to be open.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

router = ModelRouter()
usage_tracker = UsageTracker()
key_manager = KeyManager()

# Code-Fix Mode: a new 3-agent verified-fix pipeline, mounted alongside the
# existing quick-answer routes. Reuses the shared router + key_manager so
# onboarded API keys work the same way. See codefix/.
from codefix.api import create_code_fix_router  # noqa: E402

app.include_router(create_code_fix_router(router, key_manager))


class QueryRequest(BaseModel):
    prompt: str
    page_context: Optional[str] = None
    selected_text: Optional[str] = None
    model_provider: Literal["gemini", "openai", "claude", "ollama"] = "gemini"
    model_name: Optional[str] = None  # e.g. "llama3" for ollama, overrides provider default


class QueryResponse(BaseModel):
    response: str
    provider_used: str
    tokens_used: int
    estimated_co2_grams: float
    response_time_ms: float


class OnboardingRequest(BaseModel):
    provider: Literal["gemini", "openai", "claude", "ollama"]
    api_key: Optional[str] = None  # not required for ollama (local inference)


@app.get("/")
def root():
    return {"service": "Cyclops API", "status": "running"}


@app.post("/onboard")
def onboard(request: OnboardingRequest, x_session_id: str = Header(...)):
    """
    Stores an encrypted API key for the session's chosen provider.
    Ollama users skip this since inference is local — no key needed.
    """
    if request.provider == "ollama":
        return {"status": "ready", "provider": "ollama", "note": "No API key required for local inference."}

    if not request.api_key:
        raise HTTPException(status_code=400, detail=f"API key required for provider '{request.provider}'")

    key_manager.store_key(session_id=x_session_id, provider=request.provider, api_key=request.api_key)
    return {"status": "ready", "provider": request.provider}


@app.post("/query", response_model=QueryResponse)
async def query(request: QueryRequest, x_session_id: str = Header(...)):
    """
    Main endpoint hit by the browser extension whenever the user asks
    Cyclops a question about the current page or selected text.
    """
    start_time = time.time()

    # Build the full prompt: combine user prompt with any page/selection context
    full_prompt = _build_contextual_prompt(
        user_prompt=request.prompt,
        page_context=request.page_context,
        selected_text=request.selected_text,
    )

    api_key = None
    if request.model_provider != "ollama":
        api_key = key_manager.get_key(session_id=x_session_id, provider=request.model_provider)
        if not api_key:
            raise HTTPException(
                status_code=401,
                detail=f"No API key on file for provider '{request.model_provider}'. Call /onboard first.",
            )

    try:
        result = await router.generate(
            provider=request.model_provider,
            model_name=request.model_name,
            prompt=full_prompt,
            api_key=api_key,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Inference failed via {request.model_provider}: {str(e)}")

    elapsed_ms = (time.time() - start_time) * 1000

    usage_tracker.log(
        session_id=x_session_id,
        provider=request.model_provider,
        tokens=result["tokens_used"],
    )

    return QueryResponse(
        response=result["text"],
        provider_used=request.model_provider,
        tokens_used=result["tokens_used"],
        estimated_co2_grams=usage_tracker.estimate_co2(result["tokens_used"]),
        response_time_ms=round(elapsed_ms, 2),
    )


@app.get("/usage/{session_id}")
def get_usage(session_id: str):
    """Returns cumulative token usage and estimated CO2 footprint for a session."""
    return usage_tracker.get_summary(session_id)


def _build_contextual_prompt(user_prompt: str, page_context: Optional[str], selected_text: Optional[str]) -> str:
    parts = []
    if selected_text:
        parts.append(f"Selected text on page:\n{selected_text}\n")
    elif page_context:
        # Truncate page context to keep prompts within reasonable token limits
        parts.append(f"Page context:\n{page_context[:3000]}\n")

    parts.append(f"User question: {user_prompt}")
    return "\n".join(parts)


@app.get("/health")
def health_check():
    return {"status": "ok", "providers_available": ["gemini", "openai", "claude", "ollama"]}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)
