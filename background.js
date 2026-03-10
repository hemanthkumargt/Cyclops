chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "showSidebar") {
    chrome.storage.local.set({ selectedText: request.text }, () => {
      chrome.action.show();
    });
  }
});
