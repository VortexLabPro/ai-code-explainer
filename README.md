# 🚀 AI Code Explainer

> Beginner-friendly AI-powered web app that explains code in simple English, detects common errors, and suggests improvements like a coding teacher.

![AI Code Explainer Screenshot](./screenshot.png)

---

# ✨ Features

- 🧠 AI-powered code explanations
- 💻 Supports multiple programming languages
- 🔍 Automatic language detection
- 🧒 "Explain Like I am 10" mode
- ⚡ Detailed & Short explanation modes
- 🛠 Beginner-friendly error detection
- 📢 Voice explanation using browser speech
- 🌙 Dark responsive UI
- 📋 Copy output button
- ⏳ Loading animations
- 🤖 Gemini API integration
- 📴 Local fallback explanations without API key

---

# 🖼 Preview

## Main Interface

![Preview](./screenshot.png)

---

# 📂 Project Structure

```bash
Python_Things/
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

---

# 🛠 Tech Stack

- Python
- FastAPI
- HTML
- CSS
- JavaScript
- Gemini API
- Uvicorn

---

# ⚙️ Installation

## 1️⃣ Clone Repository

```bash
git clone https://github.com/VortexLabPro/ai-code-explainer.git
```

---

## 2️⃣ Open Project Folder

```bash
cd ai-code-explainer
```

---

## 3️⃣ Create Virtual Environment

```bash
py -m venv .venv
```

---

## 4️⃣ Activate Virtual Environment

### PowerShell

```powershell
.\.venv\Scripts\Activate.ps1
```

---

## 5️⃣ Install Dependencies

```bash
pip install -r requirements.txt
```

---

# 🔑 Gemini Setup (Optional)

Create `.env` file:

```bash
copy .env.example .env
```

Open `.env` and add:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

> If no API key is provided, the app still works using local beginner-friendly explanations.

---

# ▶️ Run The App

```bash
py ai_code.py
```

Open in browser:

```text
http://127.0.0.1:8000
```

---

# 📡 API Endpoint

## POST `/api/explain`

### Request

```json
{
  "code": "print('Hello')",
  "language": "auto",
  "mode": "detailed",
  "eli10": false
}
```

---

### Response

```json
{
  "language": "Python",
  "explanation": "1. Summary...",
  "source": "gemini",
  "notes": []
}
```

---

# 🧪 Sample Test Code

```python
name = "Aman"
age = 15

if age = 15:
    print "Hello " + name
```

---

# ✅ Expected Explanation

- Uses `=` instead of `==`
- Python 3 requires `print()`
- Explains:
  - What the error is
  - Why it happens
  - How to fix it

---

# 🌟 Future Improvements

- File upload support
- Syntax highlighting
- Multi-theme support
- Code execution sandbox
- Chat-style AI assistant
- Export explanation as PDF

---

# 📌 Notes

The local checker catches common beginner mistakes.

For deeper AI explanations, add your Gemini API key inside:

```text
ai_code_explainer/.env
```

or set it directly in your terminal.

---

# 📄 License

MIT License

---

# 👨‍💻 Developer

Built by:

## VortexLabPro 🚀

GitHub:  
https://github.com/VortexLabPro

---

# ⭐ Support

If you like this project:

- ⭐ Star the repository
- 🍴 Fork the project
- 🧠 Contribute ideas

---

> “Code should feel less scary for beginners.” 💚
