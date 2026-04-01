// Cyclops v2 — background service worker

chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === 'install') {
    chrome.storage.local.set({
      cyclopsProvider: 'gemini',
      cyclopsGeminiModel: 'gemini-1.5-flash',
      cyclopsOpenAIModel: 'gpt-4o-mini',
      cyclopsOllamaModel: 'llama3',
      cyclopsTemperature: 0.7,
      cyclopsMaxTokens: 1024,
      cyclopsSystemPrompt: 'You are Cyclops, a precise and helpful reading assistant. Be concise and clear.',
      cyclopsOwnData: '',
    });
  }

  chrome.contextMenus.create({
    id: "cyclops-analyze",
    title: "Analyze with Cyclops",
    contexts: ["selection"]
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "cyclops-analyze" && tab.id) {
    chrome.tabs.sendMessage(tab.id, { action: "open-cyclops" }).catch(() => {});
  }
});

chrome.commands.onCommand.addListener((command, tab) => {
  if (command === "open-cyclops" && tab.id) {
    chrome.tabs.sendMessage(tab.id, { action: "open-cyclops" }).catch(() => {});
  }
});