# AI Code Explainer

A beginner-friendly web app that explains code in simple English/Hinglish, detects common errors, and suggests improvements.

## Folder Structure

```text
Pytthon_Things/
├── ai_code.py
└── ai_code_explainer/
    ├── .env.example
    ├── README.md
    ├── requirements.txt
    ├── app/
    │   ├── __init__.py
    │   ├── main.py
    │   ├── models.py
    │   ├── services/
    │   │   ├── __init__.py
    │   │   └── explainer.py
    │   └── static/
    │       ├── index.html
    │       ├── styles.css
    │       └── app.js
    └── samples/
        └── python_bug_sample.txt
```

## Features

- Paste code in any language
- Language auto-detection
- Simple teacher-style explanation
- Error detection with clear "what, why, fix"
- Improvement suggestions
- Dark responsive UI
- Copy output button
- Loading animation
- Explain Like I am 10 toggle
- Detailed / Short mode
- Voice explanation using browser text-to-speech
- OpenAI-powered explanations when `OPENAI_API_KEY` is available
- Local fallback explanations when no API key is set

## Setup Instructions

1. Open a terminal in the project folder.

```powershell
cd D:\learning\Pytthon_Things
```

2. Create a virtual environment.

```powershell
py -m venv .venv
```

3. Activate it.

```powershell
.\.venv\Scripts\Activate.ps1
```

4. Install dependencies.

```powershell
pip install -r ai_code_explainer\requirements.txt
```

5. Optional: enable deeper AI explanations with a local `.env` file.

```powershell
Copy-Item ai_code_explainer\.env.example ai_code_explainer\.env
notepad ai_code_explainer\.env
```

Add your key inside `.env`:

```text
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4.1-mini
```

The `.env` file is ignored by Git. You can also set `OPENAI_API_KEY` directly in your terminal if you prefer. If you skip this step, the app still runs with the local beginner-friendly explainer.

6. Start the app.

```powershell
py ai_code.py
```

7. Open the app in your browser.

```text
http://127.0.0.1:8000
```

## API

### POST `/api/explain`

Request:

```json
{
  "code": "print('Hello')",
  "language": "auto",
  "mode": "detailed",
  "eli10": false
}
```

Response:

```json
{
  "language": "Python",
  "explanation": "1. Summary...",
  "source": "openai",
  "notes": []
}
```

## Sample Test Code

Use this sample to test error detection:

```python
name = "Aman"
age = 15

if age = 15:
    print "Hello " + name
```

Expected explanation:

- The condition uses `=` instead of `==`
- Python 3 needs `print("text")`
- The app explains why these errors happen and how to fix them

## Notes

The local checker catches common beginner mistakes. For deeper language-specific explanations, set `OPENAI_API_KEY` in your terminal or in `ai_code_explainer/.env` before starting the server.
