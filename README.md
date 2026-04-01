<div align="center">

# 👁 Cyclops

### AI Reading Assistant — built for how people actually consume information

**Bring any LLM into any webpage. Highlight. Ask. Learn. Without ever switching tabs.**

[![Chrome Extension](https://img.shields.io/badge/Chrome-Extension-4285F4?logo=googlechrome&logoColor=white)](https://github.com/hemanthkumargt/Cyclops)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Status](https://img.shields.io/badge/Status-Active%20Development-brightgreen)]()

</div>

---

> *I built this out of pure frustration. I was trying to understand a dense research paper, and I had 11 tabs open — the paper, ChatGPT, a dictionary, two Stack Overflow posts, and some YouTube explanations. I kept losing context every time I switched. Cyclops is my answer to that problem.*

---

## What it does

Cyclops is a Chrome extension that injects a floating AI assistant directly into your browser. Highlight any text on any webpage, trigger Cyclops with a right-click or shortcut, and get a streaming, context-aware response — layered transparently over the content you're already reading.

It's not a wrapper around ChatGPT. It's an architectural decision to bring the LLM *to the content*, not the other way around.

---

## Demo

> 📹 *Recording in progress — GIF incoming*
>
> Flow: highlight dense text on Wikipedia → right-click → "Analyze with Cyclops" → liquid glass overlay appears → AI streams a plain-English explanation token by token → type a follow-up question → extract the conversation to a new context window when memory gets long

---

## Core Features

### 🔑 BYOK — Bring Your Own Key
Your API keys (Gemini, OpenAI, Claude) are stored exclusively in `chrome.storage.local`. They never leave your browser. No Cyclops server ever sees them. Direct-to-provider API calls only.

### 🔀 Model-Agnostic Architecture
One UI, any brain. Switch between:
- **Gemini 1.5 Flash / Pro** — fast, generous free tier
- **GPT-4o / GPT-4o mini** — strong reasoning, coding
- **Claude 3.5** — nuanced long-context understanding
- **Local models via Ollama** — fully offline via `localhost:11434`
- **LM Studio / Jan.ai** — auto-detected on common ports (1234, 8080)

### 🧠 Persistent Multi-Turn Chat
Not just Q&A — full conversation history per page, stored locally, scoped to the URL. Ask a follow-up, reference something mentioned 5 messages ago. It remembers.

### ⚡ Context Extraction (Memory Management)
When a conversation gets long (>8 messages), a smart "Extract to new chat" button appears. One click: the AI summarizes the entire conversation into a dense ~250-word context block and opens a fresh chat pre-loaded with it. You keep all the relevant state, without paying for stale tokens.

### 📚 "My Data" Mode — Private RAG
Paste a textbook chapter, lecture notes, or any reference material into the extension. Toggle "My Data" in any chat session and the model answers *only from your material* — not the general web. Your private grounding layer, no vector database required.

### 🎨 Liquid Glass UI
The floating card uses `backdrop-filter: blur(72px) saturate(200%)` — it's genuinely transparent to the content behind it. You can read the webpage *through* the card while the AI is responding. Designed to feel native to the browser, not bolted on.

### ⌨️ Two Activation Modes
Cyclops never pops up uninvited. It activates only when you choose:
- `Ctrl+Shift+E` (or `Cmd+Shift+E` on Mac) — keyboard shortcut
- Right-click → "Analyze with Cyclops" — context menu

---

## How it works

```
User highlights text on any webpage
        │
        ▼
Triggers via right-click or Ctrl+Shift+E
        │
        ▼
background.js → sends message to content.js
        │
        ▼
content.js builds the floating glass card
captures selected text as context
        │
        ├─── Gemini / OpenAI / Claude ──→ Direct HTTPS to provider API
        │         (key never leaves browser)
        │
        └─── Ollama / LM Studio ─────→ localhost:11434 or :1234
                  (fully offline)
        │
        ▼
Tokens stream back via SSE / NDJSON
Rendered token-by-token with blinking cursor
```

---

## Architecture

```
cyclops/
├── extension/            # Chrome Extension (Manifest v3)
│   ├── manifest.json     # Permissions, commands, content scripts
│   ├── background.js     # Service worker — context menu, keyboard commands
│   ├── content.js        # Core: floating UI, streaming, chat, memory
│   ├── popup.html        # Settings popup — providers, keys, parameters
│   └── popup.js          # Settings logic, Ollama auto-detection
│
├── backend/              # Optional Python server (only needed for custom proxying)
│   ├── main.py           # FastAPI — multi-turn Ollama proxy, health endpoint
│   └── requirements.txt
│
├── website/              # Companion landing page
│   └── index.html        # Liquid glass landing + web chat demo
│
└── README.md
```

**Key design decisions:**
- **Zero build steps** on the extension side. Vanilla JS, no bundler, no framework. Load unpacked and go.
- **All API calls from the browser directly.** The FastAPI backend is optional — only needed if you want a persistent server-side proxy for Ollama.
- **Conversation state per page** stored in `chrome.storage.local`, keyed by a hash of the hostname + path.

---

## Tech Stack

| Layer | Tech |
|---|---|
| Extension | Vanilla JS (ES2022), Chrome Manifest v3 |
| UI | CSS `backdrop-filter`, Inject-via-DOM (no shadow DOM) |
| Streaming | SSE (`alt=sse` for Gemini), SSE for OpenAI, NDJSON for Ollama |
| Backend | Python 3.11, FastAPI, `httpx` (async) |
| Storage | `chrome.storage.local` (keys, settings, conversation history) |
| LLM APIs | Google Generative Language API, OpenAI API, Anthropic API, Ollama REST |

---

## Setup

### 1. Install the Extension (30 seconds)

```bash
git clone https://github.com/hemanthkumargt/Cyclops.git
```

1. Open `chrome://extensions/`
2. Enable **Developer Mode** (toggle, top right)
3. Click **Load unpacked** → select the `extension/` folder

### 2. Add your API key

Click the Cyclops icon in your toolbar → **API Keys** tab → paste your key.

Get a free Gemini key (1500 req/day) at [aistudio.google.com](https://aistudio.google.com) — no billing required.

### 3. (Optional) Run local models

If you have [Ollama](https://ollama.com) installed:

```bash
ollama pull llama3.2   # ~2GB, runs on most machines
```

Cyclops will auto-detect it on `localhost:11434`. No backend server needed.

### 4. (Optional) Python backend

Only needed if you want the FastAPI proxy layer:

```bash
cd backend
pip install -r requirements.txt
python main.py
# Runs on http://localhost:8000
```

---

## Use it

1. Go to any webpage (Wikipedia, docs, a paper, a news article)
2. Highlight text you want to understand
3. Press `Ctrl+Shift+E` or right-click → "Analyze with Cyclops"
4. The glass overlay appears — type your question or click a quick chip
5. When your chat gets long, hit ⚡ to extract and continue fresh

---

## Roadmap

- [ ] **Local RAG pipeline** — chunk and index PDFs into IndexedDB, query without any server
- [ ] **DOM-aware context** — pass surrounding HTML structure so the model knows *where* in a page something lives, not just the text
- [ ] **Conversation sync** — optional encrypted sync across devices via the companion web app
- [ ] **Per-site memory** — "always remember that on arxiv.org I want technical depth, on news sites I want TL;DRs"
- [ ] **Chrome Web Store release**

---

## The thinking behind it

Most AI tools assume you'll pause what you're doing and go talk to them. Cyclops assumes the opposite — that AI should live inside your workflow, not outside it.

The BYOK architecture was a deliberate call. I don't want to be in the business of managing API keys, billing users for tokens, or building the infrastructure to proxy those calls. Users bring their own keys, the extension calls providers directly, and I stay entirely out of the data path.

The context extraction feature came from a real frustration: long chats slow down, get expensive, and drift off topic. The solution isn't to delete history — it's to compress it intelligently and continue. That's essentially what humans do with long documents: we don't re-read everything, we work from a summary.

---

<div align="center">

Built with frustration, curiosity, and too many open tabs.

**[GitHub](https://github.com/hemanthkumargt/Cyclops)** · Made with ♥ by [@hemanthkumargt](https://github.com/hemanthkumargt)

</div>
