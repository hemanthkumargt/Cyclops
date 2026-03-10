let selectedText = '';

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "showSidebar") {
    selectedText = request.text;
    document.getElementById('score-bar').style.width = '0%';
    document.getElementById('score-bar').style.backgroundColor = '#4caf50';
    fetch('http://localhost:8000/analyze/', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ text: selectedText })
    })
    .then(response => response.json())
    .then(data => {
      const score = data.evidence_score * 100;
      document.getElementById('score-bar').style.width = `${score}%`;
      document.getElementById('score-bar').style.backgroundColor = '#4caf50';
    })
    .catch(error => {
      console.error('Error:', error);
    });
  }
});
