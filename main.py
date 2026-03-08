from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI()

class HighlightedText(BaseModel):
    text: str

@app.post("/analyze/")
async def analyze_text(highlighted_text: HighlightedText):
    try:
        # Placeholder for AI model interaction
        explanation = "This is a placeholder explanation."
        trust_score = 0.85  # Placeholder trust score
        return {"explanation": explanation, "trust_score": trust_score}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
