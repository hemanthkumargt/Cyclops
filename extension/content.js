'use strict';
// ═══════════════════════════════════════════════════════════════
//  Cyclops v2 — content.js
//  Full chat · Multi-model · Context extraction · Own Data
// ═══════════════════════════════════════════════════════════════

// ─── State ──────────────────────────────────────────────────────
let cyclopsCard = null;
let selectedText  = '';
let conversation  = [];   // { role, content, timestamp, isContext? }
let isStreaming   = false;
let currentSource = 'web'; // 'web' | 'data'
const EXTRACT_AT  = 8;     // messages before extract button appears

// ─── DOM helper ─────────────────────────────────────────────────
function el(tag, props = {}) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'textContent') n.textContent = v;
    else if (k === 'className') n.className = v;
    else n.setAttribute(k, v);
  }
  return n;
}
function fmt(ts) {
  return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}
function pageId() {
  return 'cy_' + btoa(location.hostname + location.pathname).replace(/\W/g, '').slice(0, 36);
}

// ─── Extension context guard ─────────────────────────────────────
function isExtensionAlive() {
  try {
    return !!(chrome && chrome.storage && chrome.storage.local);
  } catch {
    return false;
  }
}

function showRefreshBanner() {
  if (document.getElementById('cy-refresh-banner')) return;
  const b = document.createElement('div');
  b.id = 'cy-refresh-banner';
  b.style.cssText = `
    position:fixed;bottom:20px;right:20px;z-index:2147483647;
    background:linear-gradient(135deg,rgba(10,10,26,.97),rgba(6,6,18,.99));
    border:1px solid rgba(255,165,0,.4);border-radius:14px;
    padding:12px 18px;font-family:-apple-system,BlinkMacSystemFont,'Inter',sans-serif;
    font-size:12.5px;color:#fbbf24;box-shadow:0 8px 32px rgba(0,0,0,.5);
    display:flex;align-items:center;gap:10px;
  `;
  b.innerHTML = `<span>⚠</span><span>Cyclops was updated — please <strong style="color:#f97316">refresh this tab (F5)</strong> to use it.</span>
    <span style="cursor:pointer;opacity:.5;margin-left:4px" onclick="this.parentNode.remove()">✕</span>`;
  document.body.appendChild(b);
}

// ─── Storage ────────────────────────────────────────────────────
function getSettings() {
  if (!isExtensionAlive()) return Promise.reject(new Error('Extension context invalidated — please refresh this tab (F5).'));
  return new Promise(resolve =>
    chrome.storage.local.get([
      'cyclopsProvider','cyclopsGeminiKey','cyclopsOpenAIKey','cyclopsClaudeKey',
      'cyclopsGeminiModel','cyclopsOpenAIModel','cyclopsOllamaModel',
      'cyclopsOllamaEndpoint','cyclopsOllamaFormat',
      'cyclopsTemperature','cyclopsMaxTokens','cyclopsSystemPrompt','cyclopsOwnData'
    ], r => resolve({
      provider:       r.cyclopsProvider       || 'gemini',
      geminiKey:      r.cyclopsGeminiKey      || '',
      openaiKey:      r.cyclopsOpenAIKey      || '',
      claudeKey:      r.cyclopsClaudeKey      || '',
      geminiModel:    r.cyclopsGeminiModel    || 'gemini-1.5-flash',
      openaiModel:    r.cyclopsOpenAIModel    || 'gpt-4o-mini',
      ollamaModel:    r.cyclopsOllamaModel    || 'llama3',
      ollamaEndpoint: r.cyclopsOllamaEndpoint || 'http://localhost:11434',
      ollamaFormat:   r.cyclopsOllamaFormat   || 'ollama',
      temperature:    r.cyclopsTemperature    ?? 0.7,
      maxTokens:      r.cyclopsMaxTokens      ?? 1024,
      systemPrompt:   r.cyclopsSystemPrompt   || 'You are Cyclops, a precise and helpful reading assistant. Answer concisely and clearly.',
      ownData:        r.cyclopsOwnData        || '',
    }))
  );
}
function saveConv() {
  if (!isExtensionAlive()) return;
  chrome.storage.local.set({ [pageId()]: conversation });
}

// ─── Streaming API ───────────────────────────────────────────────
async function* streamGemini(msgs, s) {
  if (!s.geminiKey) throw new Error('No Gemini API key — set it in the Cyclops popup.');
  const contents = msgs.map(m => ({
    role: m.role === 'assistant' ? 'model' : 'user',
    parts: [{ text: m.content }]
  }));
  const res = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/${s.geminiModel}:streamGenerateContent?key=${s.geminiKey}&alt=sse`,
    { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        system_instruction: { parts: [{ text: s.systemPrompt }] },
        contents,
        generationConfig: { temperature: s.temperature, maxOutputTokens: s.maxTokens }
      }) }
  );
  if (!res.ok) {
    const e = await res.json().catch(() => ({}));
    const msg = e?.error?.message || `Gemini ${res.status}`;
    // Common cause: API key not activated or wrong project
    if (res.status === 400 || res.status === 404) {
      throw new Error(
        `Gemini key error: ${msg}\n\nFix: Go to aistudio.google.com → Get API key → create a NEW key and paste it in the Cyclops popup → API Keys tab.`
      );
    }
    throw new Error(msg);
  }
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = '';
  while (true) {
    const { done, value } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    const lines = buf.split('\n'); buf = lines.pop();
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      try { const d = JSON.parse(line.slice(6)); const tok = d.candidates?.[0]?.content?.parts?.[0]?.text||''; if(tok) yield tok; } catch{}
    }
  }
}

async function* streamOpenAI(msgs, s) {
  if (!s.openaiKey) throw new Error('No OpenAI API key — set it in the Cyclops popup.');
  const res = await fetch('https://api.openai.com/v1/chat/completions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${s.openaiKey}` },
    body: JSON.stringify({
      model: s.openaiModel, stream: true, temperature: s.temperature, max_tokens: s.maxTokens,
      messages: [{ role: 'system', content: s.systemPrompt }, ...msgs.map(m=>({role:m.role,content:m.content}))]
    })
  });
  if (!res.ok) { const e = await res.json().catch(()=>({})); throw new Error(e?.error?.message || `OpenAI ${res.status}`); }
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = '';
  while (true) {
    const { done, value } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    const lines = buf.split('\n'); buf = lines.pop();
    for (const line of lines) {
      if (!line.startsWith('data: ') || line.includes('[DONE]')) continue;
      try { const d = JSON.parse(line.slice(6)); const tok = d.choices?.[0]?.delta?.content||''; if(tok) yield tok; } catch{}
    }
  }
}

async function* streamOllama(msgs, s) {
  // Talk directly to Ollama — no Python backend needed
  const OLLAMA = 'http://localhost:11434';
  const res = await fetch(`${OLLAMA}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model: s.ollamaModel,
      stream: true,
      messages: [
        { role: 'system', content: s.systemPrompt },
        ...msgs.map(m => ({ role: m.role, content: m.content }))
      ]
    })
  });
  if (!res.ok) {
    const txt = await res.text().catch(() => '');
    throw new Error(`Ollama error ${res.status}: ${txt || 'Is Ollama running? Open your Ollama app.'}}`);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const lines = buf.split('\n');
    buf = lines.pop(); // keep incomplete line
    for (const line of lines) {
      if (!line.trim()) continue;
      try {
        const d = JSON.parse(line);
        const tok = d?.message?.content || '';
        if (tok) yield tok;
        if (d.done) return;
      } catch { /* skip malformed */ }
    }
  }
}

async function* streamAI(msgs, settings) {
  // Build effective settings — inject selectedText into system prompt
  const effectiveSettings = { ...settings };
  if (selectedText) {
    effectiveSettings.systemPrompt =
      settings.systemPrompt +
      `\n\nThe user has highlighted this text from the current webpage:\n"${selectedText.slice(0, 2000)}"\n\nAnswer questions with this passage as primary context.`;
  }

  // Inject own-data context into last user message if source toggle = 'data'
  let effective = msgs.map(m => ({ ...m }));
  if (currentSource === 'data' && settings.ownData) {
    const last = effective[effective.length - 1];
    if (last?.role === 'user') {
      effective[effective.length - 1] = {
        ...last,
        content: `[Context from your uploaded document]\n\n${settings.ownData.slice(0, 10000)}\n\n---\n\nUser question: ${last.content}`
      };
    }
  }

  // Strip UI-only context marker messages before sending to API
  const clean = effective.filter(m => !m.isContext);

  switch (effectiveSettings.provider) {
    case 'gemini': yield* streamGemini(clean, effectiveSettings); break;
    case 'openai': yield* streamOpenAI(clean, effectiveSettings); break;
    case 'ollama': yield* streamOllama(clean, effectiveSettings); break;
    default: throw new Error('Unknown provider: ' + effectiveSettings.provider);
  }
}

// ─── Extract to new chat ─────────────────────────────────────────
async function doExtract() {
  if (isStreaming) return;
  const btn = document.getElementById('cy-extract-btn');
  if (btn) { btn.textContent = '⟳ Summarizing…'; btn.disabled = true; }

  const settings = await getSettings();
  const transcript = conversation
    .filter(m => !m.isContext)
    .map(m => `${m.role === 'user' ? 'USER' : 'AI'}: ${m.content}`)
    .join('\n\n');
  const summaryMsg = [{
    role: 'user', timestamp: Date.now(),
    content: `Summarize this conversation densely (under 250 words). Preserve all key facts, conclusions, and context needed to continue seamlessly. Use clear sections.\n\nConversation:\n${transcript}`
  }];
  try {
    let summary = '';
    for await (const tok of streamAI(summaryMsg, settings)) summary += tok;
    conversation = [{
      role: 'assistant', timestamp: Date.now(), isContext: true,
      content: `📋 Context from previous session:\n\n${summary}`
    }];
    saveConv();
    // Re-render
    const msgsEl = document.getElementById('cy-messages');
    if (msgsEl) {
      msgsEl.innerHTML = '';
      conversation.forEach(m => msgsEl.appendChild(buildMsgEl(m)));
    }
    updateExtractBar();
  } catch (e) {
    if (btn) { btn.textContent = '⚡ Extract to new chat'; btn.disabled = false; }
  }
}

// ─── Build message element ───────────────────────────────────────
function buildMsgEl(msg, streaming = null) {
  const isUser = msg.role === 'user';
  const wrap = el('div', { className: `cy-msg ${isUser ? 'cy-user' : 'cy-ai'}${msg.isContext ? ' cy-ctx' : ''}` });

  if (!isUser) {
    const avatar = el('div', { className: 'cy-avatar', textContent: '◉' });
    const body   = el('div', { className: 'cy-body' });
    const text   = el('div', { className: 'cy-text' });
    text.textContent = msg.content || '';
    if (streaming) { streaming.textEl = text; const cur = el('span',{className:'cy-cursor'}); text.appendChild(cur); streaming.cursor = cur; }
    body.appendChild(text);
    if (!streaming) {
      const foot = el('div', { className: 'cy-foot' });
      const time = el('span', { className: 'cy-time', textContent: fmt(msg.timestamp||Date.now()) });
      const copy = el('button', { className: 'cy-copy', textContent: 'Copy' });
      copy.onclick = () => { navigator.clipboard.writeText(msg.content); copy.textContent = 'Copied!'; setTimeout(()=>copy.textContent='Copy',1500); };
      foot.append(time, copy); body.appendChild(foot);
    }
    wrap.append(avatar, body);
  } else {
    const body = el('div', { className: 'cy-body' });
    const text = el('div', { className: 'cy-text', textContent: msg.content });
    const foot = el('div', { className: 'cy-foot' });
    foot.appendChild(el('span', { className: 'cy-time', textContent: fmt(msg.timestamp||Date.now()) }));
    body.append(text, foot); wrap.appendChild(body);
  }
  return wrap;
}

// ─── Update extract bar ──────────────────────────────────────────
function updateExtractBar() {
  const bar = document.getElementById('cy-extract-bar');
  if (!bar) return;
  const count = conversation.filter(m => !m.isContext).length;
  bar.style.display = count >= EXTRACT_AT ? 'flex' : 'none';
  const btn = document.getElementById('cy-extract-btn');
  if (btn && count >= EXTRACT_AT) { btn.textContent = '⚡ Extract to new chat'; btn.disabled = false; }
}

// ─── Send message ────────────────────────────────────────────────
async function sendMessage(text) {
  if (isStreaming || !text.trim()) return;
  isStreaming = true;

  // Hide chips
  const chips = document.getElementById('cy-chips');
  if (chips) chips.style.display = 'none';

  // Add user message
  const userMsg = { role: 'user', content: text.trim(), timestamp: Date.now() };
  conversation.push(userMsg);
  saveConv();
  const msgsEl = document.getElementById('cy-messages');
  msgsEl.appendChild(buildMsgEl(userMsg));

  // Placeholder AI message
  const aiMsg = { role: 'assistant', content: '', timestamp: Date.now() };
  const streaming = {};
  const aiEl = buildMsgEl(aiMsg, streaming);
  msgsEl.appendChild(aiEl);
  msgsEl.scrollTop = msgsEl.scrollHeight;

  // Disable input
  const input = document.getElementById('cy-input');
  const sendBtn = document.getElementById('cy-send');
  if (input) input.disabled = true;
  if (sendBtn) sendBtn.disabled = true;

  const settings = await getSettings();
  try {
    for await (const tok of streamAI(conversation, settings)) {
      aiMsg.content += tok;
      if (streaming.textEl) streaming.textEl.textContent = aiMsg.content;
      if (streaming.cursor) streaming.textEl.appendChild(streaming.cursor);
      msgsEl.scrollTop = msgsEl.scrollHeight;
    }
  } catch (e) {
    aiMsg.content = '⚠ ' + e.message;
    if (streaming.textEl) { streaming.textEl.textContent = aiMsg.content; streaming.textEl.style.color = '#f87171'; }
  }

  // Finalise
  if (streaming.cursor) streaming.cursor.remove();
  // Add footer to AI el
  const body = aiEl.querySelector('.cy-body');
  if (body) {
    const foot = el('div', { className: 'cy-foot' });
    const time = el('span', { className: 'cy-time', textContent: fmt(aiMsg.timestamp) });
    const copy = el('button', { className: 'cy-copy', textContent: 'Copy' });
    copy.onclick = () => { navigator.clipboard.writeText(aiMsg.content); copy.textContent = 'Copied!'; setTimeout(()=>copy.textContent='Copy',1500); };
    foot.append(time, copy); body.appendChild(foot);
  }

  conversation.push(aiMsg);
  saveConv();
  updateExtractBar();
  isStreaming = false;
  if (input) { input.disabled = false; input.focus(); }
  if (sendBtn) sendBtn.disabled = false;
  msgsEl.scrollTop = msgsEl.scrollHeight;
}

// ─── Inject CSS ──────────────────────────────────────────────────
function injectStyles() {
  if (document.getElementById('cyclops-style')) return;
  const s = document.createElement('style');
  s.id = 'cyclops-style';
  s.textContent = `
    #cyclops-card {
      position:fixed; z-index:2147483647;
      width:480px; max-height:580px;
      display:flex; flex-direction:column;
      background: rgba(8, 8, 20, 0.45);
      backdrop-filter: blur(72px) saturate(200%) brightness(1.12);
      -webkit-backdrop-filter: blur(72px) saturate(200%) brightness(1.12);
      border: 1px solid rgba(255,255,255,0.12);
      border-radius:20px;
      box-shadow:
        0 0 0 0.5px rgba(255,255,255,.06) inset,
        0 24px 64px rgba(0,0,0,.4),
        0 0 0 1px rgba(0,210,255,.04) inset,
        0 0 120px rgba(0,210,255,.06);
      font-family:-apple-system,BlinkMacSystemFont,'Inter','SF Pro Text',sans-serif;
      font-size:13px; color:#e2e8f0; overflow:hidden;
      animation:cyIn .28s cubic-bezier(.34,1.56,.64,1) both;
      user-select:none;
    }
    #cyclops-card::before {
      content:''; position:absolute; inset:0; border-radius:20px; pointer-events:none;
      background: linear-gradient(
        135deg,
        rgba(255,255,255,0.07) 0%,
        rgba(0,210,255,0.04) 30%,
        rgba(255,255,255,0.02) 60%,
        rgba(0,255,157,0.03) 100%
      );
      z-index:0;
    }
    #cyclops-card::after {
      content:''; position:absolute; inset:0; border-radius:20px; padding:1px; pointer-events:none;
      background: linear-gradient(135deg,
        rgba(0,210,255,.5),
        rgba(255,255,255,.08) 30%,
        rgba(0,255,157,.2) 60%,
        rgba(130,80,255,.3) 80%,
        rgba(0,210,255,.5)
      );
      background-size:300% 300%; animation:cyBorder 6s ease infinite;
      -webkit-mask:linear-gradient(#fff 0 0) content-box,linear-gradient(#fff 0 0);
      -webkit-mask-composite:xor; mask-composite:exclude;
    }
    @keyframes cyIn { from{opacity:0;transform:scale(.91) translateY(10px)} to{opacity:1;transform:scale(1) translateY(0)} }
    @keyframes cyBorder { 0%,100%{background-position:0% 50%} 50%{background-position:100% 50%} }

    /* Header */
    #cy-header {
      display:flex; align-items:center; gap:8px; padding:11px 14px 10px;
      border-bottom:1px solid rgba(255,255,255,.06); cursor:grab; flex-shrink:0;
      background: rgba(255,255,255,0.03);
      position:relative; z-index:1;
    }
    #cy-header:active{cursor:grabbing}
    .cy-logo{font-size:17px;color:#00d2ff;text-shadow:0 0 14px rgba(0,210,255,.6);line-height:1;flex-shrink:0}
    .cy-brand{font-size:10.5px;font-weight:700;letter-spacing:.22em;color:#f1f5f9}
    #cy-badge {
      padding:2px 8px; border-radius:999px; font-size:9.5px;
      background:rgba(0,210,255,.08); border:1px solid rgba(0,210,255,.2); color:rgba(0,210,255,.85);
    }
    .cy-hbtn {
      width:26px;height:26px;display:flex;align-items:center;justify-content:center;
      border-radius:8px;cursor:pointer;color:rgba(255,255,255,.28);transition:all .15s;font-size:13px;
    }
    .cy-hbtn:hover{background:rgba(255,255,255,.08);color:rgba(255,255,255,.7)}
    #cy-hactions{margin-left:auto;display:flex;align-items:center;gap:2px}

    /* Context strip */
    #cy-ctx-strip {
      padding:7px 14px; border-bottom:1px solid rgba(255,255,255,.05);
      background:rgba(255,255,255,.02); flex-shrink:0;
    }
    .cy-clabel{font-size:8px;letter-spacing:.18em;color:rgba(0,210,255,.5);text-transform:uppercase;margin-bottom:3px}
    #cy-ctx-text {
      font-size:11.5px;color:rgba(255,255,255,.32);line-height:1.5;
      max-height:36px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;user-select:text;
    }

    /* Messages */
    #cy-messages {
      flex:1;overflow-y:auto;padding:12px 14px;display:flex;flex-direction:column;gap:14px;min-height:80px;
    }
    #cy-messages::-webkit-scrollbar{width:3px}
    #cy-messages::-webkit-scrollbar-thumb{background:rgba(255,255,255,.08);border-radius:99px}
    .cy-msg{display:flex;gap:9px;align-items:flex-start}
    .cy-user{flex-direction:row-reverse}
    .cy-avatar {
      width:24px;height:24px;border-radius:50%;flex-shrink:0;margin-top:2px;
      background:rgba(0,210,255,.1);border:1px solid rgba(0,210,255,.2);
      display:flex;align-items:center;justify-content:center;font-size:11px;color:#00d2ff;
    }
    .cy-body{flex:1;max-width:calc(100% - 36px)}
    .cy-text{font-size:13px;line-height:1.7;white-space:pre-wrap;word-break:break-word;user-select:text}
    .cy-ai .cy-text {
      background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.07);
      border-radius:4px 12px 12px 12px;padding:9px 11px;color:#dde6f5;
    }
    .cy-user .cy-text {
      background:linear-gradient(135deg,#00d2ff,#00b4e6);
      border-radius:12px 4px 12px 12px;padding:9px 11px;color:#050518;
      box-shadow:0 4px 16px rgba(0,210,255,.25);font-weight:500;
    }
    .cy-ctx .cy-text {
      background:rgba(0,210,255,.05)!important;border:1px solid rgba(0,210,255,.12)!important;
      border-radius:8px!important;color:rgba(0,210,255,.65)!important;font-style:italic;font-size:12px!important;
    }
    .cy-foot{display:flex;align-items:center;gap:6px;margin-top:4px;padding:0 2px}
    .cy-ai .cy-foot{justify-content:flex-start}
    .cy-user .cy-foot{justify-content:flex-end}
    .cy-time{font-size:9px;color:rgba(255,255,255,.18)}
    .cy-copy {
      font-size:9px;color:rgba(255,255,255,.18);background:none;border:none;cursor:pointer;
      padding:1px 6px;border-radius:4px;font-family:inherit;transition:all .15s;
    }
    .cy-copy:hover{background:rgba(255,255,255,.07);color:rgba(255,255,255,.5)}
    .cy-cursor {
      display:inline-block;width:2px;height:13px;background:#00d2ff;border-radius:1px;
      margin-left:2px;vertical-align:middle;animation:cyBlink .65s ease-in-out infinite;
    }
    @keyframes cyBlink{0%,100%{opacity:1}50%{opacity:0}}

    /* Extract bar */
    #cy-extract-bar {
      display:none;align-items:center;gap:8px;padding:6px 14px;
      border-top:1px solid rgba(255,165,0,.1);background:rgba(255,165,0,.025);flex-shrink:0;
    }
    #cy-extract-btn {
      background:rgba(255,165,0,.08);border:1px solid rgba(255,165,0,.22);border-radius:999px;
      color:rgba(255,165,0,.85);font-size:10px;font-family:inherit;padding:4px 11px;
      cursor:pointer;transition:all .15s;
    }
    #cy-extract-btn:hover{background:rgba(255,165,0,.16);color:#ffa500}
    #cy-extract-btn:disabled{opacity:.5;cursor:not-allowed}
    .cy-src-wrap{margin-left:auto;display:flex;gap:2px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.07);border-radius:999px;padding:2px}
    .cy-src {
      font-size:9.5px;padding:2px 10px;border-radius:999px;cursor:pointer;
      color:rgba(255,255,255,.3);transition:all .15s;
    }
    .cy-src.active{background:rgba(0,210,255,.12);color:#00d2ff}

    /* Quick chips */
    #cy-chips{display:flex;gap:5px;padding:9px 14px 4px;flex-wrap:wrap;flex-shrink:0}
    .cy-chip {
      padding:4px 12px;border-radius:999px;border:1px solid rgba(255,255,255,.1);
      background:rgba(255,255,255,.04);color:rgba(255,255,255,.5);font-size:11.5px;
      cursor:pointer;transition:all .15s;white-space:nowrap;font-family:inherit;
    }
    .cy-chip:hover{border-color:rgba(0,210,255,.3);background:rgba(0,210,255,.07);color:rgba(0,210,255,.85)}

    /* Input area */
    #cy-input-area{border-top:1px solid rgba(255,255,255,.06);flex-shrink:0}
    #cy-input-row{display:flex;align-items:center;gap:8px;padding:9px 14px}
    #cy-input {
      flex:1;background:transparent;border:none;outline:none;
      color:#e2e8f0;font-size:13px;font-family:inherit;caret-color:#00d2ff;
      resize:none;max-height:72px;line-height:1.5;min-width:0;
    }
    #cy-input::placeholder{color:rgba(255,255,255,.18)}
    #cy-send {
      width:30px;height:30px;border-radius:50%;flex-shrink:0;cursor:pointer;border:none;
      background:linear-gradient(135deg,#00d2ff,#00aee0);
      display:flex;align-items:center;justify-content:center;
      font-size:13px;transition:all .15s;
      box-shadow:0 4px 14px rgba(0,210,255,.32);
    }
    #cy-send:hover{transform:scale(1.1);box-shadow:0 4px 20px rgba(0,210,255,.48)}
    #cy-send:disabled{opacity:.38;cursor:not-allowed;transform:none}
    #cy-footer-bar{padding:3px 14px 8px;font-size:9px;color:rgba(255,255,255,.1);text-align:center;letter-spacing:.08em}
  `;
  document.head.appendChild(s);
}

// ─── Build the card ──────────────────────────────────────────────
async function buildCard(x, y) {
  if (cyclopsCard) { cyclopsCard.remove(); cyclopsCard = null; }
  injectStyles();
  conversation = [];

  const settings = await getSettings();
  const providerLabel = { gemini:'Gemini Flash', openai:'GPT-4o', ollama:'Ollama', claude:'Claude' }[settings.provider] || settings.provider;

  cyclopsCard = el('div', { id:'cyclops-card' });

  // ── Header ──────────────────────────────────────────────────
  const header = el('div', { id:'cy-header' });
  const logo   = el('div', { className:'cy-logo', textContent:'◉' });
  const brand  = el('div', { className:'cy-brand', textContent:'CYCLOPS' });
  const badge  = el('div', { id:'cy-badge', textContent: providerLabel });
  const hacts  = el('div', { id:'cy-hactions' });
  const closeB = el('div', { className:'cy-hbtn', textContent:'✕' });
  closeB.onclick = () => { cyclopsCard.remove(); cyclopsCard = null; };
  hacts.appendChild(closeB);
  header.append(logo, brand, badge, hacts);

  // ── Context strip ────────────────────────────────────────────
  const strip = el('div', { id:'cy-ctx-strip' });
  const clbl  = el('div', { className:'cy-clabel', textContent:'Selected text' });
  const ctxt  = el('div', { id:'cy-ctx-text', textContent: selectedText });
  strip.append(clbl, ctxt);

  // ── Messages ─────────────────────────────────────────────────
  const msgs = el('div', { id:'cy-messages' });

  // ── Extract bar ──────────────────────────────────────────────
  const extBar  = el('div', { id:'cy-extract-bar' });
  const extBtn  = el('button', { id:'cy-extract-btn', textContent:'⚡ Extract to new chat' });
  extBtn.onclick = doExtract;
  const srcWrap = el('div', { className:'cy-src-wrap' });
  const srcWeb  = el('div', { className:'cy-src active', textContent:'🌐 Web', 'data-src':'web' });
  const srcData = el('div', { className:'cy-src', textContent:'📚 My Data', 'data-src':'data' });
  [srcWeb, srcData].forEach(b => b.onclick = () => {
    currentSource = b.dataset.src;
    srcWeb.classList.toggle('active', currentSource==='web');
    srcData.classList.toggle('active', currentSource==='data');
  });
  srcWrap.append(srcWeb, srcData); extBar.append(extBtn, srcWrap);

  // ── Quick chips ──────────────────────────────────────────────
  const chipsRow = el('div', { id:'cy-chips' });
  [['Explain','Explain this in simple, clear terms'],
   ['Summarize','Summarize this in 2–3 sentences'],
   ['Bullets','List the key points as bullet points'],
   ['Translate','Translate this to English']
  ].forEach(([label, prompt]) => {
    const c = el('button', { className:'cy-chip', textContent:label });
    c.onclick = () => sendMessage(prompt);
    chipsRow.appendChild(c);
  });

  // ── Input ────────────────────────────────────────────────────
  const inputArea = el('div', { id:'cy-input-area' });
  const inputRow  = el('div', { id:'cy-input-row' });
  const input     = el('textarea', { id:'cy-input', placeholder:'Ask anything about this…', rows:1 });
  const sendBtn   = el('button', { id:'cy-send', title:'Send' });
  sendBtn.innerHTML = '↑';

  input.addEventListener('keydown', e => {
    e.stopPropagation();
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault(); const v = input.value.trim();
      if (v) { input.value = ''; sendMessage(v); }
    }
    // Auto-resize
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 72) + 'px';
  });
  sendBtn.onclick = () => { const v = input.value.trim(); if (v) { input.value = ''; sendMessage(v); } };

  inputRow.append(input, sendBtn); inputArea.appendChild(inputRow);
  const footerBar = el('div', { id:'cy-footer-bar', textContent:`Cyclops · ${providerLabel}` });

  // ── Source toggle also in extract bar when enough msgs ───────
  // Always show source toggle (small, bottom)
  const srcAlways = el('div', { className:'cy-src-wrap', style:'margin-left:auto' });
  const sW2 = el('div', { className:'cy-src active', textContent:'🌐 Web', 'data-src':'web' });
  const sD2 = el('div', { className:'cy-src', textContent:'📚 My Data', 'data-src':'data' });
  [sW2, sD2].forEach(b => b.onclick = () => {
    currentSource = b.dataset.src;
    [sW2,srcWeb].forEach(x=>x.classList.toggle('active',currentSource==='web'));
    [sD2,srcData].forEach(x=>x.classList.toggle('active',currentSource==='data'));
  });
  srcAlways.append(sW2, sD2); inputRow.insertBefore(srcAlways, sendBtn);

  // ── Assemble ─────────────────────────────────────────────────
  cyclopsCard.append(header, strip, msgs, extBar, chipsRow, inputArea, footerBar);

  // Position
  const cx = Math.min(Math.max(x - 100, 8), window.innerWidth - 496);
  const cy = ( y - 600 < 8 ) ? y + 16 : y - 600;
  cyclopsCard.style.cssText += `left:${cx}px;top:${Math.max(cy,8)}px`;
  document.body.appendChild(cyclopsCard);
  makeDraggable(cyclopsCard, header);

  // Auto-ask with selected text as context, display placeholder
  const contextMsg = { role:'user', content:`Context: "${selectedText.slice(0,800)}"`, timestamp:Date.now(), isContext:true };
  // Don't push as real message — it will be injected into every call automatically
  // But DO show it in the strip (already done above)

  setTimeout(() => input.focus(), 60);
}

// ─── Selection listeners ─────────────────────────────────────────

let lastX = window.innerWidth / 2;
let lastY = window.innerHeight / 2;

document.addEventListener('mousemove', e => {
  lastX = e.clientX;
  lastY = e.clientY;
});

if (isExtensionAlive()) {
  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (msg.action === 'open-cyclops') {
      if (!isExtensionAlive()) { showRefreshBanner(); return; }
      const sel = window.getSelection().toString().trim();
      if (sel.length > 3) {
        selectedText = sel;
        buildCard(lastX, lastY);
      } else {
        // Show a non-blocking tooltip instead of alert
        const t = document.createElement('div');
        t.style.cssText = `position:fixed;bottom:20px;right:20px;z-index:2147483647;
          background:rgba(10,10,26,.96);border:1px solid rgba(0,210,255,.25);border-radius:10px;
          padding:10px 16px;font-family:-apple-system,sans-serif;font-size:12px;
          color:rgba(0,210,255,.85);box-shadow:0 4px 20px rgba(0,0,0,.4);`;
        t.textContent = '👁 Cyclops: Highlight some text first, then activate.';
        document.body.appendChild(t);
        setTimeout(() => t.remove(), 2500);
      }
    }
  });
} else {
  showRefreshBanner();
}

document.addEventListener('mousedown', e => {
  if (cyclopsCard && !e.target.closest('#cyclops-card')) {
    cyclopsCard.remove(); cyclopsCard = null;
  }
});

// ─── Draggable ───────────────────────────────────────────────────
function makeDraggable(card, handle) {
  let sx, sy, sl, st;
  handle.addEventListener('mousedown', e => {
    if (e.target.closest('.cy-hbtn')) return;
    e.preventDefault(); sx=e.clientX; sy=e.clientY;
    sl=parseInt(card.style.left)||0; st=parseInt(card.style.top)||0;
    document.addEventListener('mousemove', drag);
    document.addEventListener('mouseup', stopDrag);
  });
  function drag(e) { card.style.left=(sl+e.clientX-sx)+'px'; card.style.top=(st+e.clientY-sy)+'px'; }
  function stopDrag() { document.removeEventListener('mousemove',drag); document.removeEventListener('mouseup',stopDrag); }
}