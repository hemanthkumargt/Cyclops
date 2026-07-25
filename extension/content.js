/**
 * Cyclops content script.
 * Injects a floating, draggable toolbar that appears on text selection
 * and talks to the local FastAPI backend for inference.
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

function createToolbar() {
  const el = document.createElement("div");
  el.id = "cyclops-toolbar";
  el.innerHTML = `
    <div id="cyclops-header">
      <span>Cyclops</span>
      <button id="cyclops-close">&times;</button>
    </div>
    <div id="cyclops-body">
      <div id="cyclops-response">Select text on the page, then ask a question.</div>
      <input id="cyclops-input" type="text" placeholder="Ask about this page or selection..." />
      <button id="cyclops-send">Ask</button>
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
}

function attachToolbarEvents() {
  const header = toolbar.querySelector("#cyclops-header");
  const closeBtn = toolbar.querySelector("#cyclops-close");
  const sendBtn = toolbar.querySelector("#cyclops-send");
  const input = toolbar.querySelector("#cyclops-input");

  // Draggable toolbar
  header.addEventListener("mousedown", (e) => {
    isDragging = true;
    const rect = toolbar.getBoundingClientRect();
    dragOffset.x = e.clientX - rect.left;
    dragOffset.y = e.clientY - rect.top;
  });

  document.addEventListener("mousemove", (e) => {
    if (!isDragging) return;
    toolbar.style.left = `${e.clientX - dragOffset.x}px`;
    toolbar.style.top = `${e.clientY - dragOffset.y}px`;
  });

  document.addEventListener("mouseup", () => {
    isDragging = false;
  });

  closeBtn.addEventListener("click", () => {
    toolbar.style.display = "none";
  });

  sendBtn.addEventListener("click", () => sendQuery());
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendQuery();
  });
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
      headers: {
        "Content-Type": "application/json",
        "X-Session-Id": SESSION_ID,
      },
      body: JSON.stringify({
        prompt,
        selected_text: toolbar.dataset.selectedText || null,
        page_context: toolbar.dataset.selectedText ? null : document.body.innerText.slice(0, 3000),
        model_provider: "ollama", // default to local inference, no key required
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

document.addEventListener("mouseup", () => {
  const selection = window.getSelection().toString().trim();
  if (selection.length > 3) {
    showToolbar(selection);
  }
});
