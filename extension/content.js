/**
 * Cyclops content script.
 * Injects a floating, draggable toolbar that appears on text selection.
 *
 * Two modes:
 *   - Quick Answer : the original one-shot /query flow (unchanged behaviour).
 *   - Code-Fix     : sends the selection + an error to the 3-agent /code-fix
 *                    pipeline, shows live progress, then the verified fix,
 *                    a diff, the PM diagnosis, the QA verdict and stats.
 */

const API_BASE = "http://localhost:8001";
const SESSION_ID = (() => {
  let id = localStorage.getItem("cyclops_session_id");
  if (!id) {
    id = "sess_" + Math.random().toString(36).slice(2);
    localStorage.setItem("cyclops_session_id", id);
  }
  return id;
})();

let toolbar = null;
let isDragging = false;
let dragOffset = { x: 0, y: 0 };
let mode = "quick"; // "quick" | "codefix"

function createToolbar() {
  const el = document.createElement("div");
  el.id = "cyclops-toolbar";
  el.innerHTML = `
    <div id="cyclops-header">
      <span>Cyclops</span>
      <div id="cyclops-modes">
        <button class="cyclops-mode active" data-mode="quick">Quick</button>
        <button class="cyclops-mode" data-mode="codefix">Code-Fix</button>
      </div>
      <button id="cyclops-close">&times;</button>
    </div>

    <!-- Quick Answer view (original behaviour) -->
    <div id="cyclops-body" class="cyclops-view">
      <div id="cyclops-response">Select text on the page, then ask a question.</div>
      <input id="cyclops-input" type="text" placeholder="Ask about this page or selection..." />
      <button id="cyclops-send">Ask</button>
    </div>

    <!-- Code-Fix view -->
    <div id="cyclops-codefix" class="cyclops-view" style="display:none;">
      <label class="cyclops-label">Buggy code</label>
      <textarea id="cf-code" class="cyclops-area" rows="5" placeholder="Paste or select Python code..."></textarea>
      <label class="cyclops-label">Error / traceback</label>
      <textarea id="cf-error" class="cyclops-area" rows="3" placeholder="Paste the error or traceback..."></textarea>
      <label class="cyclops-label">Expected behavior (optional)</label>
      <input id="cf-expected" class="cyclops-area" type="text" placeholder="e.g. sum of the list" />
      <div class="cyclops-row">
        <select id="cf-provider" class="cyclops-select">
          <option value="ollama" selected>Ollama (local)</option>
          <option value="gemini">Gemini</option>
          <option value="openai">OpenAI</option>
          <option value="claude">Claude</option>
        </select>
        <button id="cf-fix">Fix</button>
      </div>
      <div id="cf-progress" class="cyclops-progress"></div>
      <div id="cf-result" class="cyclops-result"></div>
    </div>
  `;
  document.body.appendChild(el);
  return el;
}

function showToolbar(selectedText) {
  if (!toolbar) {
    toolbar = createToolbar();
    attachToolbarEvents();
  }
  toolbar.style.display = "block";
  toolbar.dataset.selectedText = selectedText || "";
  // In Code-Fix mode, prefill the code box from the selection.
  if (mode === "codefix" && selectedText) {
    const codeBox = toolbar.querySelector("#cf-code");
    if (codeBox && !codeBox.value.trim()) codeBox.value = selectedText;
  }
}

function setMode(next) {
  mode = next;
  toolbar.querySelectorAll(".cyclops-mode").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === next);
  });
  toolbar.querySelector("#cyclops-body").style.display = next === "quick" ? "block" : "none";
  toolbar.querySelector("#cyclops-codefix").style.display = next === "codefix" ? "block" : "none";
  // Opportunistically prefill code from the last selection.
  if (next === "codefix") {
    const sel = toolbar.dataset.selectedText || "";
    const codeBox = toolbar.querySelector("#cf-code");
    if (sel && !codeBox.value.trim()) codeBox.value = sel;
  }
}

function attachToolbarEvents() {
  const header = toolbar.querySelector("#cyclops-header");
  const closeBtn = toolbar.querySelector("#cyclops-close");
  const sendBtn = toolbar.querySelector("#cyclops-send");
  const input = toolbar.querySelector("#cyclops-input");

  // Draggable toolbar (drag only from the title, not the mode buttons).
  header.addEventListener("mousedown", (e) => {
    if (e.target.closest("#cyclops-modes") || e.target.id === "cyclops-close") return;
    isDragging = true;
    const rect = toolbar.getBoundingClientRect();
    dragOffset.x = e.clientX - rect.left;
    dragOffset.y = e.clientY - rect.top;
  });
  document.addEventListener("mousemove", (e) => {
    if (!isDragging) return;
    toolbar.style.left = `${e.clientX - dragOffset.x}px`;
    toolbar.style.top = `${e.clientY - dragOffset.y}px`;
    toolbar.style.right = "auto";
  });
  document.addEventListener("mouseup", () => { isDragging = false; });

  closeBtn.addEventListener("click", () => { toolbar.style.display = "none"; });

  // Mode toggle.
  toolbar.querySelectorAll(".cyclops-mode").forEach((b) =>
    b.addEventListener("click", () => setMode(b.dataset.mode))
  );

  // Quick Answer (unchanged).
  sendBtn.addEventListener("click", () => sendQuery());
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") sendQuery(); });

  // Code-Fix.
  toolbar.querySelector("#cf-fix").addEventListener("click", () => runCodeFix());
}

async function sendQuery() {
  const input = toolbar.querySelector("#cyclops-input");
  const responseEl = toolbar.querySelector("#cyclops-response");
  const prompt = input.value.trim();
  if (!prompt) return;

  responseEl.textContent = "Thinking...";
  try {
    const res = await fetch(`${API_BASE}/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Session-Id": SESSION_ID },
      body: JSON.stringify({
        prompt,
        selected_text: toolbar.dataset.selectedText || null,
        page_context: toolbar.dataset.selectedText ? null : document.body.innerText.slice(0, 3000),
        model_provider: "ollama",
      }),
    });
    if (!res.ok) throw new Error(`Server returned ${res.status}`);
    const data = await res.json();
    responseEl.textContent = data.response;
    input.value = "";
  } catch (err) {
    responseEl.textContent = `Error: ${err.message}. Is the Cyclops backend running on localhost:8001?`;
  }
}

// --- Code-Fix flow ---------------------------------------------------------

const STAGE_LABELS = {
  queued: "Queued…",
  diagnosing: "Diagnosing…",
  writing_fix: "Writing fix",
  verifying: "Verifying (running your code)…",
  done: "Done",
  error: "Error",
};

async function runCodeFix() {
  const code = toolbar.querySelector("#cf-code").value.trim();
  const error = toolbar.querySelector("#cf-error").value.trim();
  const expected = toolbar.querySelector("#cf-expected").value.trim();
  const provider = toolbar.querySelector("#cf-provider").value;
  const progressEl = toolbar.querySelector("#cf-progress");
  const resultEl = toolbar.querySelector("#cf-result");
  const fixBtn = toolbar.querySelector("#cf-fix");

  if (!code || !error) {
    progressEl.textContent = "Please provide both the buggy code and the error.";
    return;
  }

  resultEl.innerHTML = "";
  fixBtn.disabled = true;
  progressEl.textContent = "Starting…";

  try {
    // 1. Kick off the run.
    const startRes = await fetch(`${API_BASE}/code-fix`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Session-Id": SESSION_ID },
      body: JSON.stringify({
        code, error, language: "python",
        expected_behavior: expected || null,
        provider,
      }),
    });
    if (startRes.status === 401) {
      throw new Error(`No API key for '${provider}'. Onboard a key, or use Ollama (local).`);
    }
    if (!startRes.ok) throw new Error(`Server returned ${startRes.status}`);
    const { run_id } = await startRes.json();

    // 2. Poll until the run finishes, updating the live progress line.
    const final = await pollRun(run_id, progressEl, code);
    renderResult(resultEl, progressEl, final, code);
  } catch (err) {
    progressEl.textContent = `Error: ${err.message}. Is the backend running on localhost:8001?`;
  } finally {
    fixBtn.disabled = false;
  }
}

async function pollRun(runId, progressEl, originalCode) {
  // Poll the status endpoint; show the latest stage from the events endpoint.
  while (true) {
    await sleep(500);
    const [statusRes, eventsRes] = await Promise.all([
      fetch(`${API_BASE}/code-fix/${runId}`, { headers: { "X-Session-Id": SESSION_ID } }),
      fetch(`${API_BASE}/code-fix/${runId}/events`, { headers: { "X-Session-Id": SESSION_ID } }),
    ]);
    const status = await statusRes.json();
    const events = (await eventsRes.json()).events || [];
    const last = events[events.length - 1];
    if (last) {
      let label = STAGE_LABELS[last.stage] || last.stage;
      if (last.stage === "writing_fix") label += ` (attempt ${(last.attempt || 0) + 1})`;
      progressEl.textContent = label;
    }
    if (status.status !== "running") {
      if (status.status === "error") throw new Error(status.error || "pipeline error");
      return status.result;
    }
  }
}

function renderResult(resultEl, progressEl, result, originalCode) {
  if (!result) { progressEl.textContent = "No result returned."; return; }
  const m = result.metrics || {};
  const verdictClass = result.status === "passed" ? "cf-pass" : "cf-review";
  const verdictText = result.status === "passed"
    ? "✓ Verified — fix passed real execution"
    : "⚠ Needs human review — no verified fix in 3 attempts";

  resultEl.innerHTML = `
    <div class="cf-verdict ${verdictClass}">${verdictText}</div>

    <div class="cf-section-title">Fixed code</div>
    <pre class="cf-code-block">${escapeHtml(result.fixed_code || "(none)")}</pre>

    <div class="cf-section-title">Diff vs original</div>
    <pre class="cf-diff">${renderDiff(originalCode, result.fixed_code || "")}</pre>

    <div class="cf-section-title">Diagnosis (PM)</div>
    <div class="cf-text">${escapeHtml(result.diagnosis || "")}</div>

    <div class="cf-section-title">QA verdict</div>
    <div class="cf-text">${escapeHtml((result.qa && result.qa.reason) || "")}</div>

    <div class="cf-stats">
      <span>Attempts: <b>${result.attempts}</b></span>
      <span>Tokens: <b>${m.tokens_total ?? (m.tokens_in || 0) + (m.tokens_out || 0)}</b></span>
      <span>Cost: <b>$${(m.cost_usd ?? 0).toFixed(6)}</b></span>
      <span>Time: <b>${(m.time_s ?? 0).toFixed(2)}s</b></span>
    </div>
  `;
  progressEl.textContent = "";
}

// Minimal line-based diff (LCS) so the result panel shows what changed without
// pulling in a diff library. Not a full unified diff — just +/-/space markers.
function renderDiff(a, b) {
  const al = a.split("\n"), bl = b.split("\n");
  const n = al.length, mm = bl.length;
  const dp = Array.from({ length: n + 1 }, () => new Array(mm + 1).fill(0));
  for (let i = n - 1; i >= 0; i--)
    for (let j = mm - 1; j >= 0; j--)
      dp[i][j] = al[i] === bl[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);

  const out = [];
  let i = 0, j = 0;
  while (i < n && j < mm) {
    if (al[i] === bl[j]) { out.push(`<span class="cf-eq">  ${escapeHtml(al[i])}</span>`); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { out.push(`<span class="cf-del">- ${escapeHtml(al[i])}</span>`); i++; }
    else { out.push(`<span class="cf-add">+ ${escapeHtml(bl[j])}</span>`); j++; }
  }
  while (i < n) out.push(`<span class="cf-del">- ${escapeHtml(al[i++])}</span>`);
  while (j < mm) out.push(`<span class="cf-add">+ ${escapeHtml(bl[j++])}</span>`);
  return out.join("\n");
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

// Show the toolbar on a text selection (preserves original trigger).
document.addEventListener("mouseup", () => {
  if (isDragging) return;
  const selection = window.getSelection().toString().trim();
  if (selection.length > 3) showToolbar(selection);
});
