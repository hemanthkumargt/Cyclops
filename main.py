import sys
from fastapi import FastAPI, Request
from pydantic import BaseModel
import requests

app = FastAPI()

class HighlightedText(BaseModel):
    text: str

@app.post("/analyze/")
async def analyze_text(highlighted_text: HighlightedText):
    text = highlighted_text.text
    
    # Send the text to the Ollama model
    payload = {
        "model": "qwen2.5-coder:7b",
        "prompt": text,
        "stream": False
    }
    response = requests.post("http://127.0.0.1:11434/api/generate", json=payload)
    ai_response = response.json()
    
    # Add an evidence_score field to the response
    evidence_score = 85  # Example score, can be dynamically calculated based on the response
    ai_response["evidence_score"] = evidence_score
    
    # Add model field to the response
    ai_response["model"] = "qwen2.5-coder:7b"
    
    # Return the response text as the explanation field
    ai_response["explanation"] = ai_response.pop("text")
    
    return ai_response

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
