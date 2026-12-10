from fastapi import FastAPI

app = FastAPI(title="sophiAI Support Agent")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
