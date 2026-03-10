document.addEventListener('mouseup', function() {
  const selection = window.getSelection().toString().trim();
  if (selection) {
    chrome.runtime.sendMessage({ action: "showSidebar", text: selection });
  }
});

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "showSidebar") {
    // Check if the sidebar already exists
    const existingSidebar = document.querySelector('.cyclops-sidebar');
    if (existingSidebar) {
      return;
    }

    const sidebar = document.createElement('div');
    sidebar.className = 'cyclops-sidebar';
    sidebar.style.position = 'fixed';
    sidebar.style.top = '0';
    sidebar.style.right = '0';
    sidebar.style.width = '350px';
    sidebar.style.height = '100vh';
    sidebar.style.backgroundColor = '#0a0a0f';
    sidebar.style.borderLeft = '1px solid #00ff9d';
    sidebar.style.display = 'flex';
    sidebar.style.flexDirection = 'column';
    sidebar.style.alignItems = 'center';
    sidebar.style.justifyContent = 'center';
    sidebar.style.zIndex = '999999';
    sidebar.style.padding = '20px';
    sidebar.style.fontFamily = 'JetBrains Mono, monospace';

    const closeButton = document.createElement('div');
    closeButton.textContent = 'X';
    closeButton.style.position = 'absolute';
    closeButton.style.top = '10px';
    closeButton.style.right = '10px';
    closeButton.style.cursor = 'pointer';
    closeButton.addEventListener('click', () => {
      sidebar.remove();
    });

    const logo = document.createElement('div');
    logo.textContent = '◉ CYCLOPS';
    logo.style.fontSize = '24px';
    logo.style.fontWeight = 'bold';
    logo.style.marginBottom = '20px';

    const textBox = document.createElement('div');
    textBox.textContent = request.text;
    textBox.style.backgroundColor = '#121212';
    textBox.style.color = '#ffffff';
    textBox.style.padding = '10px';
    textBox.style.borderRadius = '5px';
    textBox.style.marginBottom = '20px';

    const explanation = document.createElement('div');
    explanation.textContent = 'Explanation will appear here.';
    explanation.style.fontSize = '16px';
    explanation.style.marginBottom = '20px';

    const scoreBar = document.createElement('div');
    scoreBar.style.width = '80%';
    scoreBar.style.height = '20px';
    scoreBar.style.backgroundColor = '#333333';
    scoreBar.style.borderRadius = '10px';
    scoreBar.style.marginBottom = '20px';

    const scoreBarInner = document.createElement('div');
    scoreBarInner.style.height = '100%';
    scoreBarInner.style.backgroundColor = '#00ff9d';
    scoreBarInner.style.borderRadius = '10px';
    scoreBar.appendChild(scoreBarInner);

    const modelName = document.createElement('div');
    modelName.textContent = 'Model: GPT-4';
    modelName.style.fontSize = '14px';

    sidebar.appendChild(closeButton);
    sidebar.appendChild(logo);
    sidebar.appendChild(textBox);
    sidebar.appendChild(explanation);
    sidebar.appendChild(scoreBar);
    sidebar.appendChild(modelName);

    document.body.appendChild(sidebar);

    fetch('http://localhost:8000/analyze/', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ text: request.text })
    })
    .then(response => response.json())
    .then(data => {
      const score = data.evidence_score * 100;
      scoreBarInner.style.width = `${score}%`;
    })
    .catch(error => {
      console.error('Error:', error);
    });
  }
});
