// Cyclops v2 — popup.js
'use strict';

// ── Tab switching ────────────────────────────────────────────────────────────
document.querySelectorAll('.tab').forEach(tab => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.pane').forEach(p => p.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById('pane-' + tab.dataset.tab).classList.add('active');
  });
});

// ── Load all settings ────────────────────────────────────────────────────────
chrome.storage.local.get([
  'cyclopsProvider',
  'cyclopsGeminiKey', 'cyclopsOpenAIKey', 'cyclopsClaudeKey',
  'cyclopsGeminiModel', 'cyclopsOpenAIModel', 'cyclopsOllamaModel',
  'cyclopsOllamaEndpoint',
  'cyclopsTemperature', 'cyclopsMaxTokens', 'cyclopsSystemPrompt', 'cyclopsOwnData'
], r => {
  // Provider
  const provider = r.cyclopsProvider || 'gemini';
  setActiveProvider(provider);

  // Keys
  if (r.cyclopsGeminiKey)  document.getElementById('gemini-key').value  = r.cyclopsGeminiKey;
  if (r.cyclopsOpenAIKey)  document.getElementById('openai-key').value  = r.cyclopsOpenAIKey;
  if (r.cyclopsClaudeKey)  document.getElementById('claude-key').value  = r.cyclopsClaudeKey;

  // Models
  const SAFE_GEMINI_MODEL = 'gemini-1.5-flash';
  if (r.cyclopsGeminiModel !== SAFE_GEMINI_MODEL) {
    chrome.storage.local.set({ cyclopsGeminiModel: SAFE_GEMINI_MODEL });
  }
  document.getElementById('gemini-model-select').value = SAFE_GEMINI_MODEL;
  if (r.cyclopsOpenAIModel)  document.getElementById('openai-model-select').value  = r.cyclopsOpenAIModel;

  // Ollama endpoint
  const ep = r.cyclopsOllamaEndpoint || '';
  document.getElementById('ollama-endpoint').value = ep;

  // Sliders
  const temp = r.cyclopsTemperature ?? 0.7;
  document.getElementById('temp-slider').value  = temp;
  document.getElementById('temp-val').textContent = temp;

  const toks = r.cyclopsMaxTokens ?? 1024;
  document.getElementById('tokens-slider').value = toks;
  document.getElementById('tokens-val').textContent = toks;

  // System prompt
  if (r.cyclopsSystemPrompt) document.getElementById('system-prompt').value = r.cyclopsSystemPrompt;

  // Own data
  if (r.cyclopsOwnData) {
    document.getElementById('own-data').value = r.cyclopsOwnData;
    updateDataCount(r.cyclopsOwnData);
  }
});

// ── Provider buttons ─────────────────────────────────────────────────────────
function setActiveProvider(p) {
  document.querySelectorAll('.provider-btn').forEach(b => b.classList.toggle('active', b.dataset.provider === p));
  // Show correct model section
  document.getElementById('gemini-model-section').style.display  = p === 'gemini'  ? 'block' : 'none';
  document.getElementById('openai-model-section').style.display  = p === 'openai'  ? 'block' : 'none';
  document.getElementById('ollama-model-section').style.display  = p === 'ollama'  ? 'block' : 'none';
  
  const statusSection = document.getElementById('ollama-status-section');
  if (statusSection) {
    statusSection.style.display = p === 'ollama' ? 'block' : 'none';
  }
}

document.querySelectorAll('.provider-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    const p = btn.dataset.provider;
    setActiveProvider(p);
    chrome.storage.local.set({ cyclopsProvider: p });
    if (p === 'ollama') checkOllamaStatus();
  });
});

// ── API key inputs — auto-save on blur ───────────────────────────────────────
function makeKeyInput(inputId, storageKey, savedId) {
  const input = document.getElementById(inputId);
  const saved = document.getElementById(savedId);
  input.addEventListener('change', () => {
    chrome.storage.local.set({ [storageKey]: input.value.trim() }, () => {
      saved.textContent = '✓ Saved';
      setTimeout(() => saved.textContent = '', 2000);
    });
  });
}
makeKeyInput('gemini-key', 'cyclopsGeminiKey', 'gemini-key-saved');
makeKeyInput('openai-key', 'cyclopsOpenAIKey', 'openai-key-saved');
makeKeyInput('claude-key', 'cyclopsClaudeKey', 'claude-key-saved');

// ── Show/hide key toggles ────────────────────────────────────────────────────
document.querySelectorAll('.show-key').forEach(btn => {
  btn.addEventListener('click', () => {
    const input = document.getElementById(btn.dataset.target);
    input.type = input.type === 'password' ? 'text' : 'password';
  });
});

// ── Model selects ─────────────────────────────────────────────────────────────
document.getElementById('gemini-model-select').addEventListener('change', e => {
  chrome.storage.local.set({ cyclopsGeminiModel: e.target.value });
});
document.getElementById('openai-model-select').addEventListener('change', e => {
  chrome.storage.local.set({ cyclopsOpenAIModel: e.target.value });
});
document.getElementById('ollama-model-select').addEventListener('change', e => {
  chrome.storage.local.set({ cyclopsOllamaModel: e.target.value });
});

// ── Sliders ───────────────────────────────────────────────────────────────────
document.getElementById('temp-slider').addEventListener('input', e => {
  document.getElementById('temp-val').textContent = e.target.value;
  chrome.storage.local.set({ cyclopsTemperature: parseFloat(e.target.value) });
});
document.getElementById('tokens-slider').addEventListener('input', e => {
  document.getElementById('tokens-val').textContent = e.target.value;
  chrome.storage.local.set({ cyclopsMaxTokens: parseInt(e.target.value) });
});

// ── System prompt ─────────────────────────────────────────────────────────────
document.getElementById('system-prompt').addEventListener('change', e => {
  chrome.storage.local.set({ cyclopsSystemPrompt: e.target.value }, () => {
    document.getElementById('prompt-saved').textContent = '✓ Saved';
    setTimeout(() => document.getElementById('prompt-saved').textContent = '', 2000);
  });
});

// ── Own Data ──────────────────────────────────────────────────────────────────
function updateDataCount(text) {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  const el = document.getElementById('data-count');
  el.textContent = text ? `${words.toLocaleString()} words · ${Math.ceil(words/500)} chunk(s)` : '';
}

document.getElementById('own-data').addEventListener('input', e => {
  updateDataCount(e.target.value);
});

document.getElementById('save-data-btn').addEventListener('click', () => {
  const val = document.getElementById('own-data').value;
  chrome.storage.local.set({ cyclopsOwnData: val }, () => {
    document.getElementById('data-count').textContent = '✓ Saved — ' + document.getElementById('data-count').textContent;
    setTimeout(() => updateDataCount(val), 2000);
  });
});

document.getElementById('clear-data-btn').addEventListener('click', () => {
  document.getElementById('own-data').value = '';
  chrome.storage.local.set({ cyclopsOwnData: '' });
  document.getElementById('data-count').textContent = 'Cleared';
  setTimeout(() => document.getElementById('data-count').textContent = '', 1500);
});

// ── Ollama health check ───────────────────────────────────────────────────────
const dot        = document.getElementById('status-dot');
const statusText = document.getElementById('status-text');
const refreshBtn = document.getElementById('refresh-btn');

// ── Ollama endpoint save ──────────────────────────────────────────────────────
document.getElementById('ollama-endpoint').addEventListener('change', e => {
  chrome.storage.local.set({ cyclopsOllamaEndpoint: e.target.value.trim() });
  checkOllamaStatus();
});

// ── Ollama health check (auto-detects port) ───────────────────────────────────
const CANDIDATE_ENDPOINTS = [
  'http://localhost:11434',  // Ollama default
  'http://localhost:1234',   // LM Studio default
  'http://localhost:8080',   // Open WebUI
];

async function tryEndpoint(base) {
  // Try Ollama format first: /api/tags
  try {
    const r = await fetch(`${base}/api/tags`, { signal: AbortSignal.timeout(1500) });
    if (r.ok) {
      const d = await r.json();
      const models = (d.models || []).map(m => m.name);
      if (models.length > 0) return { base, models, format: 'ollama' };
    }
  } catch {}
  // Try OpenAI-compatible format: /v1/models
  try {
    const r = await fetch(`${base}/v1/models`, { signal: AbortSignal.timeout(1500) });
    if (r.ok) {
      const d = await r.json();
      const models = (d.data || []).map(m => m.id);
      if (models.length > 0) return { base, models, format: 'openai' };
    }
  } catch {}
  return null;
}

async function checkOllamaStatus() {
  dot.className = 'dot'; statusText.className = 'status-text'; statusText.textContent = 'Detecting…';
  refreshBtn.innerHTML = '<span class="spinning">⟳</span>';
  try {
    // Use saved endpoint first, then auto-detect
    const saved = document.getElementById('ollama-endpoint').value.trim();
    const toTry = saved ? [saved, ...CANDIDATE_ENDPOINTS.filter(e => e !== saved)] : CANDIDATE_ENDPOINTS;

    let found = null;
    for (const base of toTry) {
      found = await tryEndpoint(base);
      if (found) break;
    }

    if (found) {
      // Save detected endpoint
      chrome.storage.local.set({
        cyclopsOllamaEndpoint: found.base,
        cyclopsOllamaFormat: found.format
      });
      document.getElementById('ollama-endpoint').value = found.base;
      dot.className = 'dot ok'; statusText.className = 'status-text ok';
      statusText.textContent = `✓ ${found.models.length} model(s) at ${found.base.replace('http://','')}`;
      const sel = document.getElementById('ollama-model-select');
      chrome.storage.local.get(['cyclopsOllamaModel'], r => {
        const saved = r.cyclopsOllamaModel;
        sel.innerHTML = found.models.map(m =>
          `<option value="${m}"${m === saved ? ' selected' : ''}>${m}</option>`
        ).join('');
        if (!saved) chrome.storage.local.set({ cyclopsOllamaModel: found.models[0] });
      });
    } else {
      dot.className = 'dot error'; statusText.className = 'status-text error';
      statusText.innerHTML = 'No local AI found — checked ports 11434, 1234, 8080 &nbsp;<a href="https://ollama.com/download" target="_blank" style="color:#00d2ff;text-decoration:none">↗ Get Ollama</a>';
    }
  } catch (e) {
    dot.className = 'dot error'; statusText.className = 'status-text error';
    statusText.textContent = 'Detection failed: ' + e.message;
  } finally {
    refreshBtn.innerHTML = '⟳';
  }
}

refreshBtn.addEventListener('click', checkOllamaStatus);
checkOllamaStatus();
