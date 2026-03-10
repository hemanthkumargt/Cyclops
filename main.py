import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()

class HighlightedText(BaseModel):
    text: str

@app.post("/analyze/")
async def analyze_text(highlighted_text: HighlightedText):
    try:
        payload = {
            "model": "qwen2.5-coder:7b",
            "prompt": highlighted_text.text,
            "stream": False
        }
        response = requests.post("http://127.0.0.1:11434/api/generate", json=payload)
        data = response.json()
        return {
            "explanation": data.get("response", "No response"),
            "evidence_score": 85,
            "model": "qwen2.5-coder:7b"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)