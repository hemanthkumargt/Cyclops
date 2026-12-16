# Cyclops — Real-Time AI Browser Assistant

A Chrome extension with a floating, draggable toolbar that understands the
page you're on (or text you've selected) and answers questions about it —
without switching tabs or copy-pasting into a separate AI chat.

## What it does

Select text on any webpage, and a floating toolbar appears. Ask it a
question, and it sends the selection (or general page context) to a FastAPI
backend, which routes the request to whichever LLM provider you've configured —
Gemini, OpenAI, Claude, or a fully local Ollama model.

## Code-Fix Mode

Cyclops also has a **Code-Fix Mode**: instead of one LLM call, a buggy Python
snippet goes through a 3-agent (PM → Dev → QA) LangGraph pipeline that *runs*
the proposed fix in a sandbox — grounded in the real environment via an MCP
server — before showing it to you, with a bounded retry loop and per-fix
metrics. It's additive and lives in [`codefix/`](codefix/). See
[`codefix/README.md`](codefix/README.md) for setup, architecture, and the viva
notes.

## Architecture

```
Chrome Extension (content.js)
        |
        v
FastAPI Backend (main.py)
        |
        v
  ModelRouter ---> Gemini / OpenAI / Claude / Ollama
        |
        v
  UsageTracker (tokens + CO2 estimate)
  KeyManager (encrypted API key storage)
```

| Component | Responsibility |
|---|---|
| `content.js` | Injects the floating toolbar, detects text selection, sends queries |
| `main.py` | FastAPI app — `/query`, `/onboard`, `/usage` endpoints |
| `providers/router.py` | Model-agnostic dispatch to Gemini/OpenAI/Claude/Ollama |
| `providers/usage_tracker.py` | Tracks tokens per session, estimates CO2 footprint |
| `security/key_manager.py` | Fernet-encrypted storage for user API keys |

## Tech stack

- **Backend:** Python, FastAPI, httpx (async HTTP calls to provider APIs)
- **Extension:** Chrome Manifest V3, vanilla JS content script
- **Model support:** Gemini, OpenAI, Claude (via API key) + Ollama (local inference, no key needed)
- **Security:** API keys encrypted at rest with Fernet symmetric encryption

## How to run

### 1. Start the backend

```bash
git clone https://github.com/hemanthkumargt/Cyclops.git
cd Cyclops
pip install -r requirements.txt
uvicorn main:app --reload --port 8001
```

### 2. Load the extension

1. Go to `chrome://extensions`
2. Enable **Developer mode**
3. Click **Load unpacked**, select the `extension/` folder
4. Select text on any webpage — the Cyclops toolbar appears

### 3. (Optional) Run a local model with Ollama

```bash
ollama pull llama3
ollama serve
```

With Ollama running, no API key is needed — Cyclops defaults to local inference.

To use Gemini/OpenAI/Claude instead, call `/onboard` with your provider and API key,
and set `model_provider` accordingly in the query.

## Why it's built this way

Most AI browser tools either require a paid API key from day one or lock you
into one provider. Cyclops defaults to Ollama so it works out of the box with
zero cost and zero signup, but the routing layer is provider-agnostic — swapping
to a hosted model is a one-line change in the request body, not a rewrite.

The usage tracker exists because token cost and environmental footprint are
usually invisible to end users. Surfacing it in the UI was a deliberate choice,
not an afterthought.
