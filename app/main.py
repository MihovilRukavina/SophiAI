from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.routers import console, customer

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(
    title="sophiAI Support Agent",
    description="sophiAI, the AI customer support agent of AdriaTel (a fictional telecom).",
    openapi_tags=[
        {"name": "customer", "description": "The customer chat. Demo: no login."},
        {"name": "console", "description": "The human agent console. Needs X-Console-Token."},
    ],
)
app.include_router(customer.router)
app.include_router(console.router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(Exception)
def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # The client gets a short JSON error; the stack trace only goes to the server log.
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def chat_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "chat.html")


@app.get("/console", include_in_schema=False)
def console_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "console.html")
