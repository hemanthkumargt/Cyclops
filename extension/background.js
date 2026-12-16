// Cyclops background service worker.
// Currently minimal — handles extension lifecycle events.
// Reserved for future features: context menu integration, keyboard shortcuts.

chrome.runtime.onInstalled.addListener(() => {
  console.log("Cyclops installed.");
});
