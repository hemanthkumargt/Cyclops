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
    
    # Extract explanation from the response
    explanation = ai_response.get("response", "")
    
    # Return a clean dict with explanation, evidence_score, and model
    return {
        "explanation": explanation,
        "evidence_score": 85,
        "model": "qwen2.5-coder:7b"
    }
