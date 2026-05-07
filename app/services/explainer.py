from __future__ import annotations

import ast
import os
import re
import time
import json
import sqlite3
import hashlib
import asyncio
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - dependency is listed in requirements.
    load_dotenv = None

from ..models import ExplainMode, ExplainResponse


SYSTEM_PROMPT = """You are a friendly programming teacher.
Explain code for beginners aged 12 to 16.
Use simple English with light Hinglish where natural.
Avoid heavy jargon. If you must use a technical word, explain it simply.
Use real-life examples when helpful.

Always reply in this exact structure:
1. Summary
2. Step-by-step explanation
3. Variables & functions explanation
4. Errors (if any)
5. Improved Code (if needed)

For errors, explain:
- What is wrong
- Why it happens
- How to fix it
"""


@dataclass
class ErrorFinding:
    title: str
    problem: str
    why: str
    fix: str


class CodeExplainer:
    """Builds beginner explanations with OpenAI when configured, plus a local fallback."""

    def __init__(self) -> None:
        self._load_environment()
        self.model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.gemini_api_key = os.getenv("GEMINI_API_KEY")
        self.gemini_model = os.getenv("GEMINI_MODEL", "models/gemini-flash-latest")
        self.use_gemini = os.getenv("USE_GEMINI", "").lower() in {"1", "true", "yes"}
        self.disable_ai = os.getenv("AI_CODE_EXPLAINER_DISABLE_AI", "").lower() in {
            "1",
            "true",
            "yes",
        }
        # simple in-memory cache for explanations to reduce repeated AI requests
        self._cache: dict[str, tuple[float, object]] = {}
        self._cache_ttl = int(os.getenv("EXPLAIN_CACHE_TTL", "600"))
        self._cache_max = int(os.getenv("EXPLAIN_CACHE_MAX", "500"))
        # optional persistent sqlite cache (set EXPLAIN_CACHE_DB=/path/to/db)
        self._cache_db_path = os.getenv("EXPLAIN_CACHE_DB", "")
        self._db_conn: sqlite3.Connection | None = None
        if self._cache_db_path:
            try:
                self._init_db_cache(self._cache_db_path)
            except Exception:
                self._db_conn = None

    def _load_environment(self) -> None:
        if load_dotenv is None:
            return

        package_dir = Path(__file__).resolve().parents[2]
        workspace_dir = package_dir.parent
        for env_path in (workspace_dir / ".env", package_dir / ".env"):
            load_dotenv(env_path, override=False)

    async def explain(
        self,
        code: str,
        language: str | None,
        mode: ExplainMode,
        eli10: bool,
    ) -> ExplainResponse:
        detected_language = self.detect_language(code, language)
        # caching key (includes code hash and parameters)
        key_raw = f"{detected_language}|{mode}|{eli10}|" + hashlib.sha256(code.encode('utf-8')).hexdigest()
        cached = self._get_cache(key_raw)
        if cached:
            return cached
        notes: list[str] = []

        if self.disable_ai:
            notes.append(
                "AI is disabled, so local explanation was used. Set AI_CODE_EXPLAINER_DISABLE_AI=false to enable AI."
            )
        elif self.use_gemini and self.gemini_api_key:
            try:
                explanation = await self._explain_with_gemini(
                    code=code,
                    language=detected_language,
                    mode=mode,
                    eli10=eli10,
                )
                return ExplainResponse(
                    language=detected_language,
                    explanation=explanation,
                    source="gemini",
                    notes=notes,
                )
            except Exception as exc:
                notes.append("Gemini request failed, so local explanation was used instead.")
                notes.append(str(exc))
        elif self.api_key and not self.disable_ai:
            try:
                # run blocking OpenAI client in thread to avoid blocking the event loop
                explanation = await asyncio.to_thread(
                    self._explain_with_openai,
                    code,
                    detected_language,
                    mode,
                    eli10,
                )
                return ExplainResponse(
                    language=detected_language,
                    explanation=explanation,
                    source="openai",
                    notes=notes,
                )
            except Exception as exc:
                notes.append(
                    "OpenAI request failed, so local explanation was used instead."
                )
                notes.append(str(exc))
        else:
            notes.append(
                "No AI API key set. Add GEMINI_API_KEY or OPENAI_API_KEY for AI explanations."
            )

        explanation = self._explain_locally(
            code=code,
            language=detected_language,
            mode=mode,
            eli10=eli10,
        )
        resp = ExplainResponse(
            language=detected_language,
            explanation=explanation,
            source="local",
            notes=notes,
        )
        try:
            self._set_cache(key_raw, resp)
        except Exception:
            pass
        return resp

    def _get_cache(self, key: str) -> ExplainResponse | None:
        entry = self._cache.get(key)
        if not entry:
            # try sqlite cache if available
            if self._db_conn:
                try:
                    cur = self._db_conn.execute("SELECT ts, v FROM cache WHERE k = ?", (key,))
                    row = cur.fetchone()
                    if row:
                        ts, v = row
                        if time.time() - ts <= self._cache_ttl:
                            return ExplainResponse.parse_raw(v)
                        else:
                            try:
                                self._db_conn.execute("DELETE FROM cache WHERE k = ?", (key,))
                                self._db_conn.commit()
                            except Exception:
                                pass
                except Exception:
                    pass
            return None
        ts, value = entry
        if time.time() - ts > self._cache_ttl:
            try:
                del self._cache[key]
            except KeyError:
                pass
            return None
        return value

    def _set_cache(self, key: str, value: ExplainResponse) -> None:
        # simple bounded cache: evict oldest when exceeding max
        if len(self._cache) >= self._cache_max:
            # find oldest
            oldest = min(self._cache.items(), key=lambda kv: kv[1][0])[0]
            try:
                del self._cache[oldest]
            except KeyError:
                pass
        self._cache[key] = (time.time(), value)
        # also persist to sqlite if configured
        if self._db_conn:
            try:
                self._db_conn.execute(
                    "INSERT OR REPLACE INTO cache (k, ts, v) VALUES (?, ?, ?)",
                    (key, time.time(), value.json()),
                )
                self._db_conn.commit()
            except Exception:
                pass

    def _init_db_cache(self, path: str) -> None:
        try:
            db_path = Path(path)
            if not db_path.parent.exists():
                db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_path), check_same_thread=False)
            conn.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, ts REAL, v TEXT)")
            conn.commit()
            self._db_conn = conn
        except Exception:
            self._db_conn = None

    def _explain_with_openai(
        self,
        code: str,
        language: str,
        mode: ExplainMode,
        eli10: bool,
    ) -> str:
        from openai import OpenAI

        client = OpenAI(api_key=self.api_key)
        depth = "Give a short answer." if mode == "short" else "Give a detailed answer."
        age_rule = (
            "Explain even more simply, like the learner is 10 years old."
            if eli10
            else "Explain at age 12 to 16 level."
        )
        prompt = f"""Language: {language}
Mode: {mode}
Teaching style: Simple Hinglish/English. {depth} {age_rule}

Code:
```{language.lower()}
{code}
```
"""

        # wrap OpenAI calls with simple retry/backoff
        attempts = 3
        backoff = 0.8
        last_exc = None
        for i in range(attempts):
            try:
                if hasattr(client, "responses"):
                    response = client.responses.create(
                        model=self.model,
                        instructions=SYSTEM_PROMPT,
                        input=prompt,
                        temperature=0.2,
                        max_output_tokens=1800 if mode == "short" else 3500,
                    )
                    return response.output_text.strip()

                completion = client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.2,
                )
                return completion.choices[0].message.content.strip()
            except Exception as exc:
                last_exc = exc
                time.sleep(backoff * (2 ** i))
                continue
        raise last_exc

    async def _explain_with_gemini(
        self,
        code: str,
        language: str,
        mode: ExplainMode,
        eli10: bool,
    ) -> str:
        # prefer new genai package when available, fall back to google.generativeai
        try:
            import google.genai as genai
        except Exception:
            try:
                import google.generativeai as genai
            except Exception:
                raise

        try:
            genai.configure(api_key=self.gemini_api_key)
        except Exception:
            # some genai variants use a different config interface
            try:
                genai.configure(api_key=self.gemini_api_key)
            except Exception:
                pass

        depth = "Give a short answer." if mode == "short" else "Give a detailed answer."
        age_rule = (
            "Explain even more simply, like the learner is 10 years old."
            if eli10
            else "Explain at age 12 to 16 level."
        )
        prompt = f"""Language: {language}
Mode: {mode}
Teaching style: Simple Hinglish/English. {depth} {age_rule}

Code:
```{language.lower()}
{code}
```
"""

        # Try configured model first; if it fails, list available models and pick one
        tried_models: list[str] = []
        attempt_models = [self.gemini_model]

        try:
            # if configured model is not valid, this will raise and we fallback
            model = genai.GenerativeModel(self.gemini_model)
            attempt_models = [self.gemini_model]
        except Exception:
            attempt_models = [self.gemini_model]

        # add candidates from list_models if needed
        try:
            for m in genai.list_models():
                name = getattr(m, 'name', None) or (m.get('name') if isinstance(m, dict) else None)
                if not name or name in attempt_models:
                    continue
                # prefer models that support generateContent
                supported = getattr(m, 'supported_generation_methods', []) or []
                if 'generateContent' in supported:
                    attempt_models.append(name)
        except Exception:
            # listing failed — we'll still try configured model
            pass

        last_exc: Exception | None = None
        for candidate in attempt_models:
            tried_models.append(candidate)
            # try a few times per candidate with backoff
            attempts = 2
            for attempt in range(attempts):
                try:
                    model = genai.GenerativeModel(candidate)
                    # handle different SDK shapes
                    if hasattr(model, 'generate_content'):
                        response = model.generate_content(
                            f"{SYSTEM_PROMPT}\n\n{prompt}",
                            generation_config=getattr(genai, 'types', None) and getattr(genai.types, 'GenerationConfig', None) and genai.types.GenerationConfig(
                                temperature=0.2,
                                max_output_tokens=1800 if mode == "short" else 3500,
                            ) or None,
                        )
                        # response may be an object with .text or a dict
                        text = getattr(response, 'text', None) or (response.get('text') if isinstance(response, dict) else None)
                        if text is None:
                            # some genai returns streaming generator or nested structure
                            text = str(response)
                        return text.strip()
                    # fallback: some client provide a top-level generate() function
                    if hasattr(genai, 'generate'):
                        response = genai.generate(
                            model=candidate,
                            prompt=f"{SYSTEM_PROMPT}\n\n{prompt}",
                            temperature=0.2,
                            max_output_tokens=1800 if mode == "short" else 3500,
                        )
                        txt = getattr(response, 'text', None) or (response.get('output') if isinstance(response, dict) else None)
                        if txt:
                            return txt.strip()
                        return str(response).strip()
                except Exception as exc:
                    last_exc = exc
                    await asyncio.sleep(0.5 * (2 ** attempt))
                    continue

        # If we reach here, all Gemini attempts failed — raise the last exception
        if last_exc:
            raise last_exc
        raise RuntimeError("No Gemini model available to generate content")

    def detect_language(self, code: str, selected_language: str | None = None) -> str:
        if selected_language and selected_language.lower() != "auto":
            language_map = {
                "python": "Python",
                "javascript": "JavaScript",
                "typescript": "TypeScript",
                "html": "HTML",
                "css": "CSS",
                "java": "Java",
                "c/c++": "C/C++",
                "c#": "C#",
                "sql": "SQL",
            }
            normalized = selected_language.strip().lower()
            return language_map.get(normalized, selected_language.strip().title())

        stripped = code.strip()
        lowered = stripped.lower()

        checks: list[tuple[str, bool]] = [
            ("HTML", bool(re.search(r"<!doctype html|<html|<div|<span|<script", lowered))),
            ("CSS", bool(re.search(r"^[.#]?[a-z0-9_-]+\s*\{", stripped, re.I | re.M))),
            ("PHP", stripped.startswith("<?php")),
            ("Java", bool(re.search(r"\b(public\s+class|system\.out\.println|public\s+static\s+void\s+main)\b", lowered))),
            ("C#", bool(re.search(r"\b(console\.writeline|namespace|using\s+system)\b", lowered))),
            ("C/C++", bool(re.search(r"#include\s*<|std::|cout\s*<<|printf\s*\(", stripped))),
            ("TypeScript", bool(re.search(r"\b(interface|type\s+\w+\s*=|:\s*(string|number|boolean))\b", stripped))),
            ("Go", bool(re.search(r"\bpackage\s+main\b|\bfmt\.println\b|\bfunc\s+main\b", lowered))),
            ("Rust", bool(re.search(r"\bfn\s+main\b|\blet\s+mut\b|println!\s*\(", lowered))),
            ("Bash", stripped.startswith("#!/bin/bash") or bool(re.search(r"\b(echo|fi|then|sudo|chmod)\b", lowered))),
            ("Python", bool(re.search(r"\b(def|import|from|print|elif|self|none|true|false)\b", lowered))),
            ("JavaScript", bool(re.search(r"\b(function|const|let|var|console\.log|=>|document\.)\b", stripped))),
            ("SQL", bool(re.search(r"\b(select|insert|update|delete|from|where)\b", lowered))),
        ]
        for name, matched in checks:
            if matched:
                return name
        return "Unknown"

    def _explain_locally(
        self,
        code: str,
        language: str,
        mode: ExplainMode,
        eli10: bool,
    ) -> str:
        errors = self._find_errors(code, language)
        summary = self._summary(code, language, eli10)
        steps = self._steps(code, language, mode, eli10)
        symbols = self._symbols(code, language)
        improvements = self._improvements(code, language, errors)

        error_text = self._format_errors(errors)
        improved_code = self._improved_code_section(code, language, errors, improvements)

        return "\n\n".join(
            [
                "1. Summary\n" + summary,
                "2. Step-by-step explanation\n" + steps,
                "3. Variables & functions explanation\n" + symbols,
                "4. Errors (if any)\n" + error_text,
                "5. Improved Code (if needed)\n" + improved_code,
            ]
        )

    def _summary(self, code: str, language: str, eli10: bool) -> str:
        line_count = len([line for line in code.splitlines() if line.strip()])
        simple_note = (
            "Socho code ek recipe jaisa hai: computer steps ko order me follow karta hai."
            if eli10
            else "Think of it like a small recipe: the computer follows each instruction in order."
        )
        return (
            f"This looks like {language} code with about {line_count} useful line(s).\n"
            f"It tells the computer to do a set of actions. {simple_note}"
        )

    def _steps(
        self,
        code: str,
        language: str,
        mode: ExplainMode,
        eli10: bool,
    ) -> str:
        useful_lines = [
            (index, line.rstrip())
            for index, line in enumerate(code.splitlines(), start=1)
            if line.strip()
        ]
        limit = 8 if mode == "short" else 18
        shown_lines = useful_lines[:limit]

        if not shown_lines:
            return "- There is no visible code to explain."

        bullets: list[str] = []
        for line_number, line in shown_lines:
            explanation = self._explain_line(line.strip(), language, eli10)
            bullets.append(f"- Line {line_number}: `{line.strip()}`\n  {explanation}")

        remaining = len(useful_lines) - len(shown_lines)
        if remaining > 0:
            bullets.append(
                f"- Plus {remaining} more line(s). In detailed AI mode, those can be explained one by one too."
            )
        return "\n".join(bullets)

    def _explain_line(self, line: str, language: str, eli10: bool) -> str:
        lower = line.lower()
        teacher_suffix = "Simple words me, yeh ek chhota step hai." if eli10 else "It is one small step in the program."

        if line.startswith("#") or line.startswith("//"):
            return "This is a comment. It is a note for humans, and the computer usually ignores it."
        if lower.startswith(("import ", "from ")):
            return "This brings extra tools into the program, like taking a calculator before solving math."
        if re.match(r"(async\s+)?def\s+\w+", line) or re.match(r"function\s+\w+", line):
            return "This creates a function. A function is like a reusable mini-machine for one task."
        if re.match(r"class\s+\w+", line) or " class " in lower:
            return "This creates a class. A class is like a blueprint for making related objects."
        if lower.startswith(("if ", "if(")) or lower.startswith("if "):
            return "This checks a condition. If the answer is yes, the next block runs."
        if lower.startswith(("elif ", "else if")):
            return "This checks another condition if the first one was not true."
        if lower.startswith("else"):
            return "This runs when the earlier condition did not match."
        if lower.startswith(("for ", "while ")):
            return "This is a loop. It repeats work, like checking every item in a list."
        if lower.startswith("return"):
            return "This sends a result back from a function."
        if lower.startswith("print "):
            return "This is trying to show text on the screen. In Python 3, write it as print(...)."
        if "print(" in lower or "console.log" in lower or "system.out.println" in lower:
            return "This shows something on the screen/console so the user or developer can see it."
        if re.search(r"(^|\s)(let|const|var)\s+\w+\s*=", line) or re.search(r"^\w+\s*=", line):
            return "This stores a value in a variable. A variable is like a labelled box."
        if lower.startswith(("try", "except", "catch", "finally")):
            return "This is for handling errors so the program can respond safely."
        if lower.startswith(("select ", "insert ", "update ", "delete ")):
            return "This is a database command. It reads or changes stored data."
        return teacher_suffix

    def _symbols(self, code: str, language: str) -> str:
        functions: list[str] = []
        variables: list[str] = []
        classes: list[str] = []

        if language == "Python":
            functions, variables, classes = self._python_symbols(code)

        if not functions:
            functions = sorted(
                set(
                    re.findall(
                        r"(?:def|function|func|fn)\s+([A-Za-z_][A-Za-z0-9_]*)",
                        code,
                    )
                )
            )
        if not classes:
            classes = sorted(
                set(re.findall(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", code))
            )
        if not variables:
            variables = sorted(
                set(
                    re.findall(
                        r"(?:^|\n)\s*(?:let|const|var)?\s*([A-Za-z_][A-Za-z0-9_]*)\s*=",
                        code,
                    )
                )
            )

        lines = [
            "- Variables are labelled boxes that store values.",
            "- Functions are reusable actions, like a saved recipe.",
            "- Classes are blueprints for making objects.",
        ]
        lines.append(f"- Variables found: {', '.join(variables) if variables else 'None clearly found.'}")
        lines.append(f"- Functions found: {', '.join(functions) if functions else 'None clearly found.'}")
        lines.append(f"- Classes found: {', '.join(classes) if classes else 'None clearly found.'}")
        return "\n".join(lines)

    def _python_symbols(self, code: str) -> tuple[list[str], list[str], list[str]]:
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return [], [], []

        functions: set[str] = set()
        variables: set[str] = set()
        classes: set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.add(node.name)
            elif isinstance(node, ast.ClassDef):
                classes.add(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        variables.add(target.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                variables.add(node.target.id)

        return sorted(functions), sorted(variables), sorted(classes)

    def _find_errors(self, code: str, language: str) -> list[ErrorFinding]:
        errors: list[ErrorFinding] = []

        if language == "Python":
            try:
                ast.parse(code)
            except SyntaxError as exc:
                errors.append(
                    ErrorFinding(
                        title=f"Python syntax error near line {exc.lineno}",
                        problem=exc.msg,
                        why="Python could not understand the grammar of this line.",
                        fix="Check missing colons, brackets, quotes, indentation, or old Python 2 style syntax.",
                    )
                )

        errors.extend(self._check_pairs(code))

        if language == "Python" and re.search(r"^\s*print\s+['\"]", code, re.M):
            errors.append(
                ErrorFinding(
                    title="Old print style",
                    problem="The code uses print without parentheses.",
                    why="Python 3 needs print(...) because print is a function now.",
                    fix='Write it like: print("Hello")',
                )
            )

        if re.search(r"\b(if|while|for)\s*\(?.*[^=!<>]=[^=].*:", code):
            errors.append(
                ErrorFinding(
                    title="Possible assignment inside condition",
                    problem="A condition may be using = instead of ==.",
                    why="= stores a value, while == compares two values.",
                    fix="Use == when you want to check if two values are equal.",
                )
            )

        return errors

    def _check_pairs(self, code: str) -> list[ErrorFinding]:
        stack: list[tuple[str, int]] = []
        pairs = {")": "(", "]": "[", "}": "{"}
        openers = set(pairs.values())
        errors: list[ErrorFinding] = []
        in_string: str | None = None
        escaped = False
        line_number = 1

        for char in code:
            if char == "\n":
                line_number += 1

            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == in_string:
                    in_string = None
                continue

            if char in {"'", '"'}:
                in_string = char
                continue
            if char in openers:
                stack.append((char, line_number))
            elif char in pairs:
                if not stack or stack[-1][0] != pairs[char]:
                    errors.append(
                        ErrorFinding(
                            title=f"Unmatched `{char}` near line {line_number}",
                            problem=f"The closing symbol `{char}` does not match an opening symbol.",
                            why="Brackets work like doors: every opened door must be closed in the right order.",
                            fix="Check parentheses (), square brackets [], and curly braces {} around this line.",
                        )
                    )
                    break
                stack.pop()

        if stack:
            opener, opener_line = stack[-1]
            errors.append(
                ErrorFinding(
                    title=f"Missing closing symbol for `{opener}` near line {opener_line}",
                    problem=f"The `{opener}` symbol was opened but not closed.",
                    why="The computer gets confused when a bracket starts but never ends.",
                    fix="Add the matching closing bracket in the correct place.",
                )
            )

        if in_string:
            errors.append(
                ErrorFinding(
                    title="Unclosed string",
                    problem="A quote was opened but not closed.",
                    why="Text values need matching quotes, like \"hello\".",
                    fix="Add the missing quote at the end of the text.",
                )
            )

        return errors

    def _format_errors(self, errors: list[ErrorFinding]) -> str:
        if not errors:
            return "- No obvious errors found by the local checker.\n- Still, run the code once because some errors only appear during execution."

        blocks: list[str] = []
        for error in errors:
            blocks.append(
                "\n".join(
                    [
                        f"- {error.title}",
                        f"  What is wrong: {error.problem}",
                        f"  Why it happens: {error.why}",
                        f"  How to fix it: {error.fix}",
                    ]
                )
            )
        return "\n".join(blocks)

    def _improvements(
        self,
        code: str,
        language: str,
        errors: list[ErrorFinding],
    ) -> list[str]:
        suggestions: list[str] = []
        if errors:
            suggestions.append("Fix the errors first, then run the code again.")
        if len(code.splitlines()) > 25:
            suggestions.append("Break long code into smaller functions so each part has one clear job.")
        if not re.search(r"#|//|/\*", code):
            suggestions.append("Add a few comments for tricky lines, but keep obvious lines clean.")
        if re.search(r"\b[a-zA-Z]\b\s*=", code):
            suggestions.append("Use clearer variable names instead of one-letter names when possible.")
        if language in {"Python", "JavaScript", "TypeScript"} and "try" not in code and "catch" not in code:
            suggestions.append("Add error handling around risky work like files, network calls, or user input.")
        if not suggestions:
            suggestions.append("The code already looks small and readable. Keep names clear and test it with a few inputs.")
        return suggestions

    def _improved_code_section(
        self,
        code: str,
        language: str,
        errors: list[ErrorFinding],
        improvements: list[str],
    ) -> str:
        suggestion_text = "\n".join(f"- {item}" for item in improvements)
        fixed_code = self._simple_python_fix(code, language)

        if fixed_code and fixed_code != code:
            return f"Try this cleaned-up version:\n\n```{language.lower()}\n{fixed_code}\n```\n\nExtra tips:\n{suggestion_text}"

        return (
            "No automatic rewrite is needed from the local checker.\n"
            "Improvement tips:\n"
            f"{suggestion_text}"
        )

    def _simple_python_fix(self, code: str, language: str) -> str | None:
        if language != "Python":
            return None

        fixed = re.sub(
            r"^(\s*)print\s+(.+?)\s*$",
            r"\1print(\2)",
            code,
            flags=re.M,
        )
        fixed = re.sub(
            r"^(\s*)if\s+(.+?)\s=\s(.+?):\s*$",
            r"\1if \2 == \3:",
            fixed,
            flags=re.M,
        )
        fixed = re.sub(
            r"^(\s*)(while|elif)\s+(.+?)\s=\s(.+?):\s*$",
            r"\1\2 \3 == \4:",
            fixed,
            flags=re.M,
        )
        return fixed
