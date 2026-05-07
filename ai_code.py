"""Launcher for the AI Code Explainer app.

Run:
    py ai_code.py

Then open:
    http://127.0.0.1:8001
"""


if __name__ == "__main__":
    import uvicorn
    import os

    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "8001"))
    reload = os.getenv("APP_RELOAD", "false").lower() in {"1", "true", "yes"}

    uvicorn.run(
        "ai_code_explainer.app.main:app",
        host=host,
        port=port,
        reload=reload,
    )
