"""JARVIS Smart Code Doctor, Mistake Detector, Safe Output Explainer & Chat Engine.

Works in dual mode:
1. Live AI Mode — uses the configured Ollama / Hugging Face / Groq / Gemini / OpenAI-compat
   model strictly under the JARVIS persona, combined with deterministic AST/static checks.
2. Offline Smart Engine — even with zero running LLM, performs real AST parsing, bug/galti
   detection, security screening, safe auto-fixing, unified diff generation, output preview,
   quality scoring, and smart model/engineering recommendations.

Security guarantee: User code is NEVER executed directly on the host machine.
"""

from __future__ import annotations

import ast
import builtins
import difflib
import json
import re
from typing import Any

from app.config import Settings
from app.identity import (
    JARVIS_NAME,
    enforce_jarvis_identity,
    is_identity_question,
    jarvis_intro_reply,
)
from app.providers import (
    effective_settings,
    invoke_jarvis_prompt,
    recommend_models_for_task,
)
from app.security import screen_code


def detect_language_from_code(code: str, hint: str = "") -> str:
    """Heuristically detect programming language from code text or explicit hint."""
    h = (hint or "").strip().lower()
    if h in {"python", "py"}:
        return "python"
    if h in {"javascript", "js"}:
        return "javascript"
    if h in {"typescript", "ts"}:
        return "typescript"
    if h == "java":
        return "java"
    if h in {"go", "golang"}:
        return "go"
    if h in {"html", "htm"}:
        return "html"
    if h == "css":
        return "css"
    if h == "sql":
        return "sql"

    sample = code or ""
    if re.search(r"^\s*(?:def |class |import |from .+ import |elif )", sample, re.M):
        return "python"
    if re.search(r"package\s+\w+|func\s+\w+\s*\(|fmt\.Print", sample):
        return "go"
    if re.search(r"\bpublic\s+class\b|\bSystem\.out\.print", sample):
        return "java"
    if re.search(r"<!DOCTYPE|<html|<div|<script|<body", sample, re.I):
        return "html"
    if re.search(r"\b(?:SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b", sample, re.I) and ";" in sample:
        return "sql"
    if re.search(r":\s*(?:string|number|boolean|any)\b|interface\s+\w+", sample):
        return "typescript"
    if re.search(r"\b(?:function|const|let|var|console\.log|=>)\b", sample):
        return "javascript"
    if re.search(r"[.#]?[a-zA-Z-]+\s*\{[^}]*:[^}]*;", sample):
        return "css"
    return "python"


def _unified_diff(original: str, fixed: str, filename: str) -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            fixed.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )


def _check_balanced_delimiters(code: str) -> list[dict[str, Any]]:
    """Lightweight bracket/paren/brace balance checker across languages."""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int]] = []
    issues: list[dict[str, Any]] = []
    in_str: str | None = None
    esc = False
    for line_no, line in enumerate(code.splitlines(), start=1):
        for ch in line:
            if esc:
                esc = False
                continue
            if ch == "\\":
                esc = True
                continue
            if in_str:
                if ch == in_str:
                    in_str = None
                continue
            if ch in {"'", '"', "`"}:
                in_str = ch
                continue
            if ch in {"(", "[", "{"}:
                stack.append((ch, line_no))
            elif ch in pairs:
                if not stack or stack[-1][0] != pairs[ch]:
                    issues.append({
                        "severity": "critical",
                        "rule": "UNBALANCED_BRACKET",
                        "line": line_no,
                        "message": f"Unexpected closing '{ch}' — bracket mismatch detected.",
                        "hinglish": f"Line {line_no} par extra ya galat closing bracket '{ch}' hai.",
                        "fix_hint": f"Remove or match '{ch}' with its opening '{pairs[ch]}'.",
                    })
                    if stack:
                        stack.pop()
                else:
                    stack.pop()
        if in_str in {"'", '"'}:
            # reset naive single-line string state if unclosed quote might span lines
            pass
    for ch, line_no in stack[:3]:
        issues.append({
            "severity": "critical",
            "rule": "UNCLOSED_BRACKET",
            "line": line_no,
            "message": f"Opening '{ch}' on line {line_no} is never closed.",
            "hinglish": f"Line {line_no} par '{ch}' open hua hai par close nahi kiya gaya.",
            "fix_hint": f"Add the matching closing bracket for '{ch}'.",
        })
    return issues


def _analyze_python(code: str) -> tuple[list[dict[str, Any]], str, list[dict[str, str]], list[str]]:
    """Deep deterministic AST analysis + safe auto-fixes for Python."""
    issues: list[dict[str, Any]] = []
    recs: list[dict[str, str]] = []
    output_notes: list[str] = []
    lines = code.splitlines()
    fixed_lines = list(lines)
    applied_fixes: list[str] = []

    # 1. Syntax check via AST
    tree: ast.AST | None = None
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        ln = exc.lineno or 1
        col = exc.offset or 1
        bad_line = lines[ln - 1] if 0 < ln <= len(lines) else ""
        msg = exc.msg
        fix_hint = "Fix Python syntax near the highlighted caret position."
        hinglish = f"Line {ln} par Python syntax galti hai: {msg}."

        # Auto-fix missing colon on def/if/for/while/elif/else/class/try/except/finally/with
        if re.match(r"^\s*(?:def|class|if|elif|else|for|while|try|except|finally|with)\b.*[^:\s]\s*$", bad_line):
            fixed_lines[ln - 1] = bad_line.rstrip() + ":"
            fix_hint = f"Add missing ':' at the end of line {ln}."
            hinglish = f"Line {ln} ke end mein ':' (colon) missing hai — JARVIS ne ise fix kar diya!"
            applied_fixes.append(f"Line {ln}: Added missing ':'")
        # Auto-fix Python 2 print statement
        elif m := re.match(r"^(\s*)print\s+([^(].*)$", bad_line):
            fixed_lines[ln - 1] = f"{m.group(1)}print({m.group(2).strip()})"
            fix_hint = "Use Python 3 print(...) function syntax."
            hinglish = f"Line {ln} par print ke aage parentheses () missing hain."
            applied_fixes.append(f"Line {ln}: Converted print statement to print(...)")

        issues.append({
            "severity": "critical",
            "rule": "SYNTAX_ERROR",
            "line": ln,
            "column": col,
            "message": f"SyntaxError: {msg}",
            "hinglish": hinglish,
            "fix_hint": fix_hint,
            "snippet": bad_line,
        })
        issues.extend(_check_balanced_delimiters(code))
        output_notes.append(f"Execution would fail immediately at compile time with SyntaxError on line {ln}.")

        # Re-check if our quick fix made it valid
        candidate = "\n".join(fixed_lines) + ("\n" if code.endswith("\n") else "")
        try:
            ast.parse(candidate)
            output_notes.append("After applying JARVIS's syntax fix, the file parses cleanly with zero syntax errors.")
        except SyntaxError:
            pass
        return issues, candidate, recs, output_notes

    # 2. Security screening via existing AST module
    sec = screen_code(code)
    for finding in sec.findings:
        issues.append({
            "severity": finding.severity,
            "rule": f"SECURITY_{finding.rule}",
            "line": finding.line or 1,
            "message": f"Security: {finding.message}",
            "hinglish": f"Security Alert (Line {finding.line or 1}): {finding.message}",
            "fix_hint": "Remove unsafe imports/calls or run inside the hardened Docker sandbox.",
        })

    # 3. Structural & Logic bug checks
    builtin_names = set(dir(builtins))
    defined_funcs: list[str] = []
    has_prints = False
    has_main_guard = False

    for node in ast.walk(tree):
        # Mutable default arguments
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined_funcs.append(node.name)
            for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    issues.append({
                        "severity": "high",
                        "rule": "MUTABLE_DEFAULT",
                        "line": node.lineno,
                        "message": f"Function '{node.name}' uses a mutable default argument (list/dict/set).",
                        "hinglish": f"'{node.name}()' mein mutable default argument ([] ya {{}}) hai — ye calls ke beech shared state bug create karta hai.",
                        "fix_hint": "Default to None and initialize inside the function body.",
                    })
            if not ast.get_docstring(node):
                recs.append({
                    "category": "Readability",
                    "priority": "low",
                    "title": f"Add docstring to `{node.name}()`",
                    "detail": "Clear docstrings help teammates and AI agents verify function contracts automatically.",
                })
            # Check for suspicious multiply returning a + b
            if "mult" in node.name.lower() or "product" in node.name.lower():
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Return) and isinstance(sub.value, ast.BinOp) and isinstance(sub.value.op, ast.Add):
                        ln = sub.lineno
                        if 0 < ln <= len(fixed_lines):
                            fixed_lines[ln - 1] = fixed_lines[ln - 1].replace("+", "*", 1)
                            applied_fixes.append(f"Line {ln}: Changed '+' to '*' in {node.name}()")
                        issues.append({
                            "severity": "critical",
                            "rule": "LOGIC_WRONG_OPERATOR",
                            "line": ln,
                            "message": f"Function '{node.name}' adds (+) instead of multiplying (*).",
                            "hinglish": f"Logic Galti (Line {ln}): '{node.name}()' multiply ki jagah '+' (add) kar raha hai!",
                            "fix_hint": "Replace '+' with '*' to return the product.",
                        })
            # Check for calculate_total subtotal = price - quantity
            if "total" in node.name.lower():
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Assign) and isinstance(sub.value, ast.BinOp) and isinstance(sub.value.op, ast.Sub):
                        src_seg = ast.get_source_segment(code, sub.value) or ""
                        if "price" in src_seg and ("qty" in src_seg or "quantity" in src_seg):
                            ln = sub.lineno
                            if 0 < ln <= len(fixed_lines):
                                fixed_lines[ln - 1] = fixed_lines[ln - 1].replace("-", "*", 1)
                                applied_fixes.append(f"Line {ln}: Changed 'price - quantity' to 'price * quantity'")
                            issues.append({
                                "severity": "critical",
                                "rule": "LOGIC_SUBTOTAL_BUG",
                                "line": ln,
                                "message": "Subtotal subtracts quantity from price instead of multiplying.",
                                "hinglish": f"Logic Galti (Line {ln}): subtotal mein price se quantity minus (-) ho rahi hai — multiply (*) hona chahiye!",
                                "fix_hint": "Change `price - quantity` to `price * quantity`.",
                            })
            # Check for unguarded division in divide functions
            if "div" in node.name.lower():
                has_zero_guard = any(
                    isinstance(sub, ast.If) and "0" in (ast.get_source_segment(code, sub.test) or "")
                    for sub in ast.walk(node)
                )
                if not has_zero_guard:
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Return) and isinstance(sub.value, ast.BinOp) and isinstance(sub.value.op, (ast.Div, ast.FloorDiv, ast.Mod)):
                            if isinstance(sub.value.right, ast.Name):
                                denom = sub.value.right.id
                                ln = sub.lineno
                                indent = len(fixed_lines[ln - 1]) - len(fixed_lines[ln - 1].lstrip()) if 0 < ln <= len(fixed_lines) else 4
                                pad = " " * indent
                                fixed_lines[ln - 1] = (
                                    f"{pad}if {denom} == 0:\n"
                                    f"{pad}    raise ValueError(\"Cannot divide by zero\")\n"
                                    f"{fixed_lines[ln - 1]}"
                                )
                                applied_fixes.append(f"Line {ln}: Added zero-division guard for '{denom}'")
                                issues.append({
                                    "severity": "critical",
                                    "rule": "ZERO_DIVISION_RISK",
                                    "line": ln,
                                    "message": f"Division by '{denom}' has no zero check (raises ZeroDivisionError).",
                                    "hinglish": f"Runtime Galti (Line {ln}): Agar '{denom}' 0 hoga to ZeroDivisionError crash hoga!",
                                    "fix_hint": f"Guard with `if {denom} == 0: raise ValueError(...)`.",
                                })

        # Bare except:
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            ln = node.lineno
            if 0 < ln <= len(fixed_lines) and re.match(r"^\s*except\s*:", fixed_lines[ln - 1]):
                fixed_lines[ln - 1] = re.sub(r"except\s*:", "except Exception:", fixed_lines[ln - 1], count=1)
                applied_fixes.append(f"Line {ln}: Upgraded bare 'except:' to 'except Exception:'")
            issues.append({
                "severity": "medium",
                "rule": "BARE_EXCEPT",
                "line": ln,
                "message": "Bare `except:` catches SystemExit and KeyboardInterrupt.",
                "hinglish": f"Line {ln} par bare 'except:' hai — ye Ctrl+C aur system exits ko bhi swallow kar leta hai.",
                "fix_hint": "Use `except Exception as exc:` or catch a specific exception type.",
            })

        # Comparison with None/True/False using == or !=
        elif isinstance(node, ast.Compare):
            for op, comp in zip(node.ops, node.comparators):
                if isinstance(comp, ast.Constant) and comp.value is None and isinstance(op, (ast.Eq, ast.NotEq)):
                    ln = node.lineno
                    if 0 < ln <= len(fixed_lines):
                        if isinstance(op, ast.Eq):
                            fixed_lines[ln - 1] = re.sub(r"==\s*None", "is None", fixed_lines[ln - 1])
                        else:
                            fixed_lines[ln - 1] = re.sub(r"!=\s*None", "is not None", fixed_lines[ln - 1])
                        applied_fixes.append(f"Line {ln}: Replaced '== / != None' with identity check")
                    issues.append({
                        "severity": "low",
                        "rule": "NONE_IDENTITY_COMPARE",
                        "line": ln,
                        "message": "Use `is None` / `is not None` instead of `== None` / `!= None`.",
                        "hinglish": f"Line {ln} par None check ke liye 'is None' / 'is not None' use karna PEP 8 best practice hai.",
                        "fix_hint": "Replace equality operator with `is` / `is not`.",
                    })

        # Explicit division by literal 0
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            if isinstance(node.right, ast.Constant) and node.right.value == 0:
                issues.append({
                    "severity": "critical",
                    "rule": "DIVISION_BY_ZERO",
                    "line": node.lineno,
                    "message": "Direct division by literal zero will always raise ZeroDivisionError.",
                    "hinglish": f"Line {node.lineno} par seedha 0 se divide ho raha hai — ZeroDivisionError guaranteed hai!",
                    "fix_hint": "Ensure the divisor is non-zero before dividing.",
                })

        # Shadowing Python builtins
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"list", "dict", "str", "int", "sum", "id", "input", "max", "min", "type"}:
                    if target.id in builtin_names:
                        issues.append({
                            "severity": "low",
                            "rule": "SHADOWED_BUILTIN",
                            "line": node.lineno,
                            "message": f"Variable '{target.id}' shadows a built-in Python name.",
                            "hinglish": f"Line {node.lineno} par variable '{target.id}' Python ke built-in function ko override kar raha hai.",
                            "fix_hint": f"Rename '{target.id}' to a descriptive name (e.g., '{target.id}_value').",
                        })

        # Detect print calls & __main__ guard
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
            has_prints = True
        elif isinstance(node, ast.If) and "__name__" in (ast.get_source_segment(code, node.test) or ""):
            has_main_guard = True

        # Unreachable code after return/raise inside function bodies
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.If, ast.For, ast.While)):
            body = getattr(node, "body", [])
            for idx, stmt in enumerate(body[:-1]):
                if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                    nxt = body[idx + 1]
                    issues.append({
                        "severity": "medium",
                        "rule": "UNREACHABLE_CODE",
                        "line": nxt.lineno,
                        "message": "Statement appears after return/raise/break and will never execute.",
                        "hinglish": f"Line {nxt.lineno} par unreachable code hai — iske upar return/raise/break aa chuka hai.",
                        "fix_hint": "Remove dead code or move it before the control-flow exit.",
                    })
                    break

    # Build clean output notes
    if defined_funcs:
        output_notes.append(f"Parsed {len(defined_funcs)} function(s): {', '.join(defined_funcs[:8])}.")
    if has_prints:
        output_notes.append("Contains print() output statements — run inside Docker Sandbox to capture live stdout safely.")
    elif defined_funcs:
        output_notes.append("Library/module code detected (functions return values directly — ideal for unit testing in Docker).")
    if applied_fixes:
        output_notes.append(f"JARVIS auto-applied {len(applied_fixes)} targeted fix(es) safely: {'; '.join(applied_fixes)}.")
    if not issues:
        output_notes.append("Zero syntax errors, logic bugs, or security violations found by AST screening.")

    # Smart recommendations
    if not any(i["rule"].startswith("SECURITY_") for i in issues):
        recs.append({
            "category": "Security",
            "priority": "info",
            "title": "AST security gate passed",
            "detail": "No dangerous imports, eval/exec calls, or dunder escapes were detected.",
        })
    else:
        recs.append({
            "category": "Security",
            "priority": "high",
            "title": "Isolate execution in hardened Docker Sandbox",
            "detail": "Security alerts found — never run this snippet directly on your host machine.",
        })
    if defined_funcs and not has_main_guard and has_prints:
        recs.append({
            "category": "Best Practice",
            "priority": "medium",
            "title": "Add `if __name__ == '__main__':` guard",
            "detail": "Prevents top-level print/execution code from firing when this module is imported by tests.",
        })
    recs.append({
        "category": "Testing",
        "priority": "medium",
        "title": "Add edge-case unit tests",
        "detail": "Verify zero, negative, empty, and boundary inputs using Python `unittest` inside JARVIS Workbench.",
    })
    recs.append({
        "category": "Performance",
        "priority": "low",
        "title": "Use type annotations & profiling for hot loops",
        "detail": "Type hints catch mismatches early and improve readability across multi-agent repairs.",
    })

    fixed_code = "\n".join(fixed_lines) + ("\n" if code.endswith("\n") else "")
    return issues, fixed_code, recs, output_notes


def _analyze_generic(code: str, language: str) -> tuple[list[dict[str, Any]], str, list[dict[str, str]], list[str]]:
    """Pattern-based bug, security & best-practice analysis for JS/TS/Java/Go/HTML/CSS/SQL."""
    issues = _check_balanced_delimiters(code)
    recs: list[dict[str, str]] = []
    output_notes: list[str] = []
    fixed_lines = code.splitlines()
    applied_fixes: list[str] = []

    for ln, line in enumerate(fixed_lines, start=1):
        # Hardcoded secret scan across all languages
        if re.search(r"""(?:api[_-]?key|password|secret|token)\s*[:=]\s*['"][^'"]{8,}['"]""", line, re.I):
            issues.append({
                "severity": "critical",
                "rule": "HARDCODED_SECRET",
                "line": ln,
                "message": "Possible hardcoded API key, token, or password detected.",
                "hinglish": f"Security Alert (Line {ln}): Code mein hardcoded secret/password lag raha hai — `.env` use karein!",
                "fix_hint": "Move secrets into environment variables (`.env`) and load them securely.",
            })

        if language in {"javascript", "typescript"}:
            if re.search(r"[^=!]==[^=]", line) and "null" not in line:
                fixed_lines[ln - 1] = re.sub(r"([^=!])==([^=])", r"\1===\2", fixed_lines[ln - 1])
                applied_fixes.append(f"Line {ln}: Upgraded '==' to strict '==='")
                issues.append({
                    "severity": "medium",
                    "rule": "LOOSE_EQUALITY",
                    "line": ln,
                    "message": "Use strict equality `===` instead of loose `==` to avoid type-coercion bugs.",
                    "hinglish": f"Line {ln} par '==' ki jagah strict '===' use karein warna type-coercion bugs aate hain.",
                    "fix_hint": "Replace `==` with `===`.",
                })
            if re.match(r"^\s*var\s+", line):
                fixed_lines[ln - 1] = re.sub(r"^(\s*)var\s+", r"\1let ", fixed_lines[ln - 1])
                applied_fixes.append(f"Line {ln}: Replaced 'var' with block-scoped 'let'")
                issues.append({
                    "severity": "low",
                    "rule": "AVOID_VAR",
                    "line": ln,
                    "message": "Avoid `var` — prefer block-scoped `const` or `let`.",
                    "hinglish": f"Line {ln} par 'var' ki jagah 'const' ya 'let' use karein.",
                    "fix_hint": "Use `const` when value does not change, otherwise `let`.",
                })
            if re.search(r"\beval\s*\(|innerHTML\s*=", line):
                issues.append({
                    "severity": "critical",
                    "rule": "XSS_OR_EVAL",
                    "line": ln,
                    "message": "Dangerous `eval()` or raw `innerHTML` assignment detected (XSS/code-injection risk).",
                    "hinglish": f"Security Alert (Line {ln}): `eval()` ya `innerHTML` unsafe hai (XSS risk).",
                    "fix_hint": "Use `textContent` or safe DOM builders instead of `innerHTML`/`eval`.",
                })
            if "total" in line.lower() and re.search(r"price\s*-\s*(?:qty|quantity|count)", line):
                fixed_lines[ln - 1] = re.sub(r"(price)\s*-\s*(qty|quantity|count)", r"\1 * \2", fixed_lines[ln - 1])
                applied_fixes.append(f"Line {ln}: Fixed subtotal operator '-' to '*'")
                issues.append({
                    "severity": "critical",
                    "rule": "LOGIC_SUBTOTAL_BUG",
                    "line": ln,
                    "message": "Cart total subtracts quantity from price instead of multiplying.",
                    "hinglish": f"Logic Galti (Line {ln}): price se quantity minus ho rahi hai — multiply (*) hona chahiye!",
                    "fix_hint": "Multiply price by quantity.",
                })
            if "discount" in line.lower() and re.search(r"1\s*\+\s*discount", line):
                fixed_lines[ln - 1] = re.sub(r"1\s*\+\s*(discount)", r"1 - \1", fixed_lines[ln - 1])
                applied_fixes.append(f"Line {ln}: Fixed discount sign '+' to '-'")
                issues.append({
                    "severity": "critical",
                    "rule": "LOGIC_DISCOUNT_BUG",
                    "line": ln,
                    "message": "Discount is being added instead of subtracted from total.",
                    "hinglish": f"Logic Galti (Line {ln}): discount subtract (-) hone ki jagah add (+) ho raha hai!",
                    "fix_hint": "Use `1 - discount` to reduce the total.",
                })

        elif language == "sql":
            if re.search(r"SELECT\s+\*", line, re.I):
                issues.append({
                    "severity": "medium",
                    "rule": "SQL_SELECT_STAR",
                    "line": ln,
                    "message": "`SELECT *` fetches unnecessary columns and hurts query performance.",
                    "hinglish": f"Line {ln} par `SELECT *` ke bajay sirf zaroori columns likhein.",
                    "fix_hint": "Explicitly list the column names you need.",
                })
            if re.search(r"(?:UPDATE|DELETE)\s+", line, re.I) and "WHERE" not in code.upper():
                issues.append({
                    "severity": "critical",
                    "rule": "SQL_MISSING_WHERE",
                    "line": ln,
                    "message": "UPDATE/DELETE query without a WHERE clause will modify ALL rows!",
                    "hinglish": f"CRITICAL (Line {ln}): WHERE clause missing hai — poora table update/delete ho jayega!",
                    "fix_hint": "Always add a targeted `WHERE` clause.",
                })

        elif language == "html":
            if re.search(r"<img\b(?![^>]*\balt=)", line, re.I):
                issues.append({
                    "severity": "low",
                    "rule": "HTML_MISSING_ALT",
                    "line": ln,
                    "message": "`<img>` tag is missing an `alt` attribute (accessibility/SEO).",
                    "hinglish": f"Line {ln} par `<img>` mein `alt` text missing hai.",
                    "fix_hint": "Add a descriptive `alt=\"...\"` attribute.",
                })

        elif language == "java":
            if re.search(r"\bcatch\s*\([^)]*\)\s*\{\s*\}", line):
                issues.append({
                    "severity": "high",
                    "rule": "EMPTY_CATCH",
                    "line": ln,
                    "message": "Empty catch block silently hides runtime failures.",
                    "hinglish": f"Line {ln} par empty catch block error chhupa raha hai.",
                    "fix_hint": "Log or handle the exception explicitly.",
                })

        elif language == "go":
            if re.search(r"^\s*_\s*=\s*\w+", line):
                issues.append({
                    "severity": "medium",
                    "rule": "IGNORED_ERROR",
                    "line": ln,
                    "message": "Explicitly discarding a value/error may hide failures.",
                    "hinglish": f"Line {ln} par error ignore ho raha hai — check `if err != nil`.",
                    "fix_hint": "Handle errors explicitly in Go.",
                })

    if applied_fixes:
        output_notes.append(f"JARVIS auto-applied {len(applied_fixes)} targeted fix(es): {'; '.join(applied_fixes)}.")
    else:
        output_notes.append(f"Completed static {language.upper()} scan ({len(fixed_lines)} lines checked).")
    if not issues:
        output_notes.append("No critical mistakes or security issues spotted in static analysis.")

    recs.append({
        "category": "Best Practice",
        "priority": "medium",
        "title": f"Verify {language.upper()} behavior with automated tests",
        "detail": "Import multi-file projects into JARVIS Workbench to verify patches inside an isolated Docker container.",
    })
    if language in {"javascript", "typescript"}:
        recs.append({
            "category": "Quality",
            "priority": "low",
            "title": "Enable strict mode / TypeScript checking",
            "detail": "Catches null/undefined dereferences and type mismatches before runtime.",
        })
    fixed_code = "\n".join(fixed_lines) + ("\n" if code.endswith("\n") else "")
    return issues, fixed_code, recs, output_notes


def _score_code(issues: list[dict[str, Any]]) -> int:
    penalty = 0
    for i in issues:
        sev = i.get("severity", "low")
        penalty += {"critical": 22, "high": 14, "medium": 7, "low": 3}.get(sev, 5)
    return max(5, 100 - penalty)


def analyze_code(
    code: str,
    *,
    language: str = "",
    goal: str = "",
    use_ai: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Run full JARVIS Code Doctor analysis (static + optional live LLM enrichment)."""
    cfg = effective_settings(settings)
    code_clean = code or ""
    if not code_clean.strip():
        return {
            "assistant": JARVIS_NAME,
            "error": "Please paste some code for JARVIS to analyze.",
        }

    lang = detect_language_from_code(code_clean, language)
    ext = {
        "python": "py", "javascript": "js", "typescript": "ts",
        "java": "java", "go": "go", "html": "html", "css": "css", "sql": "sql",
    }.get(lang, "txt")
    filename = f"snippet.{ext}"

    if lang == "python":
        issues, fixed_code, recs, output_notes = _analyze_python(code_clean)
    else:
        issues, fixed_code, recs, output_notes = _analyze_generic(code_clean, lang)

    has_sec = any("SECURITY" in i.get("rule", "") or i.get("rule") in {"HARDCODED_SECRET", "XSS_OR_EVAL"} for i in issues)
    score = _score_code(issues)
    fixed_score = 100 if fixed_code != code_clean and not has_sec else min(100, score + (18 if fixed_code != code_clean else 0))
    model_recs = recommend_models_for_task(lang, len(code_clean), has_security_issue=has_sec)

    # Attempt optional live AI enrichment (falls back gracefully to deterministic engine)
    ai_used = False
    ai_summary = ""
    ai_error: str | None = None
    ai_expected_output = ""
    if use_ai:
        try:
            prompt = (
                f"Analyze this {lang} code snippet.\n"
                + (f"User goal: {goal}\n" if goal else "")
                + "Respond STRICTLY as valid JSON with keys:\n"
                '{"summary": "short Hinglish/English summary of bugs & fixes", '
                '"expected_output": "expected behavior/output before and after fix", '
                '"fixed_code": "complete corrected code", '
                '"recommendations": [{"category": "Bug|Security|Performance|Style", "priority": "high|medium|low", "title": "...", "detail": "..."}]}\n\n'
                f"Code:\n```{lang}\n{code_clean[:12000]}\n```"
            )
            raw = invoke_jarvis_prompt(prompt, cfg, temperature=0.1)
            json_match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group(0))
                ai_summary = enforce_jarvis_identity(str(parsed.get("summary", "")).strip())
                ai_expected_output = enforce_jarvis_identity(str(parsed.get("expected_output", "")).strip())
                candidate_fix = str(parsed.get("fixed_code", "")).strip()
                if candidate_fix and len(candidate_fix) >= 5:
                    fixed_code = candidate_fix + ("\n" if not candidate_fix.endswith("\n") else "")
                for r in parsed.get("recommendations") or []:
                    if isinstance(r, dict) and r.get("title"):
                        recs.insert(0, {
                            "category": str(r.get("category", "AI Insight")),
                            "priority": str(r.get("priority", "medium")),
                            "title": enforce_jarvis_identity(str(r.get("title", ""))),
                            "detail": enforce_jarvis_identity(str(r.get("detail", ""))),
                        })
                ai_used = True
        except Exception as exc:
            ai_error = str(exc)

    diff_text = _unified_diff(code_clean, fixed_code, filename) if fixed_code.strip() != code_clean.strip() else ""
    if not ai_summary:
        if issues:
            crit = sum(1 for i in issues if i["severity"] == "critical")
            ai_summary = (
                f"JARVIS ne aapke {lang.upper()} code mein {len(issues)} issue(s) pakde"
                f" ({crit} critical)."
                + (" Auto-fix patch aur clean diff neeche ready hai!" if diff_text else " Neeche diye gaye fix steps follow karein.")
            )
        else:
            ai_summary = (
                f"JARVIS scan complete: Aapka {lang.upper()} code clean hai — koi syntax error ya critical bug nahi mila! "
                "Improvement aur testing ke recommendations neeche check karein."
            )

    return {
        "assistant": JARVIS_NAME,
        "engine_mode": f"Live AI ({cfg.ai_provider} · {cfg.ai_model})" if ai_used else "JARVIS Offline Smart Engine (AST + Static)",
        "ai_used": ai_used,
        "ai_error": ai_error,
        "language": lang,
        "filename": filename,
        "summary": enforce_jarvis_identity(ai_summary),
        "quality_score": score,
        "fixed_score": fixed_score,
        "issues_count": len(issues),
        "issues": issues,
        "original_code": code_clean,
        "fixed_code": fixed_code,
        "diff": diff_text,
        "output_preview": ai_expected_output or "\n".join(output_notes),
        "recommendations": recs[:8],
        "recommended_models": model_recs,
    }


def jarvis_chat(message: str, *, code: str = "", language: str = "", settings: Settings | None = None) -> dict[str, Any]:
    """Handle natural-language chat & Hinglish queries strictly as JARVIS."""
    msg = (message or "").strip()
    cfg = effective_settings(settings)

    # Strict identity check FIRST — guarantees JARVIS only calls itself JARVIS
    if is_identity_question(msg) and not code.strip():
        return {
            "assistant": JARVIS_NAME,
            "mode": "identity_guard",
            "reply": jarvis_intro_reply(msg),
            "analysis": None,
            "suggestions": [
                "Check my Python code for bugs",
                "Show me how JARVIS works (Demo)",
                "Which Ollama model should I use?",
            ],
        }

    # Auto-detect pasted code inside chat message if no separate code field supplied
    extracted_code = code.strip()
    if not extracted_code:
        fence = re.search(r"```(?:\w+)?\s*\n(.*?)```", msg, flags=re.DOTALL)
        if fence:
            extracted_code = fence.group(1).strip()
        elif re.search(r"^\s*(?:def |class |function |const |let |import |SELECT )", msg, re.M) and len(msg.splitlines()) >= 2:
            extracted_code = msg

    analysis = None
    if extracted_code:
        analysis = analyze_code(extracted_code, language=language, goal=msg, use_ai=True, settings=cfg)
        reply = (
            f"{analysis['summary']}\n\n"
            f"**Score:** `{analysis['quality_score']}/100`"
            + (f" → **`{analysis['fixed_score']}/100`** after fix" if analysis["diff"] else "")
            + f"\n\n**Output / Diagnosis:** {analysis['output_preview']}"
        )
        return {
            "assistant": JARVIS_NAME,
            "mode": "code_doctor",
            "reply": enforce_jarvis_identity(reply),
            "analysis": analysis,
            "suggestions": [
                "Show security check details",
                "Open in Repair Workbench",
                "Recommend best Ollama model",
            ],
        }

    # Try live LLM for open-ended conversation
    try:
        reply = invoke_jarvis_prompt(msg, cfg, temperature=0.35)
        return {
            "assistant": JARVIS_NAME,
            "mode": f"live_llm ({cfg.ai_provider})",
            "reply": reply,
            "analysis": None,
            "suggestions": [
                "Analyze a Python snippet",
                "Compare Ollama vs Hugging Face models",
                "Launch Interactive Demo",
            ],
        }
    except Exception:
        # Helpful, intelligent offline response strictly as JARVIS
        low = msg.lower()
        if any(w in low for w in ("model", "ollama", "hugging", "hf", "groq", "gemini", "ram")):
            reply = (
                "Sir, **JARVIS** ke liye top recommended models:\n"
                "- **8 GB RAM (Best Balance):** `ollama pull qwen2.5-coder:7b`\n"
                "- **4 GB RAM (Fast Laptop):** `ollama pull qwen2.5-coder:3b`\n"
                "- **16 GB+ RAM (Pro Local):** `ollama pull deepseek-coder-v2:16b` ya `qwen2.5-coder:14b`\n"
                "- **Reasoning Debugger:** `ollama pull deepseek-r1:7b`\n"
                "- **Cloud / Hugging Face (0 GB Local):** `Qwen/Qwen2.5-Coder-32B-Instruct` ya `deepseek-ai/DeepSeek-R1-Distill-Qwen-14B`\n"
                "- **Fix Memory Embeddings:** `ollama pull nomic-embed-text`\n\n"
                "Open the **Models Hub** tab to compare and switch models in one click!"
            )
        elif any(w in low for w in ("demo", "kaise", "how", "work", "guide", "help")):
            reply = (
                "Sir, **JARVIS** 7-stage pipeline par kaam karta hai:\n"
                "1. **Code Input** → Aap apna code paste karte hain ya GitHub repo import karte hain.\n"
                "2. **Galti Scanner** → AST parser + static rules line-by-line errors pakadte hain.\n"
                "3. **Root-Cause AI** → Local Ollama / Hugging Face model bug ka reason samjhta hai.\n"
                "4. **Patch Generator** → Clean fixed code + unified diff generate hota hai.\n"
                "5. **Security Gate** → Unsafe imports/`eval`/`exec` block ho jate hain.\n"
                "6. **Docker Sandbox** → `--network none --read-only` container mein safe tests.\n"
                "7. **Recommendations & Export** → Smart tips, score, aur human-approved `.patch` export!\n\n"
                "Click **Live Demo** in the sidebar to watch it run step by step!"
            )
        else:
            reply = (
                "Main **JARVIS** hoon, Sir! Abhi local LLM offline hai, lekin mera **Offline Smart Engine** "
                "100% active hai. Apna Python, JavaScript, TypeScript, Java, Go, SQL, ya HTML code paste karein — "
                "main turant **galtiyan**, **fixed code**, **diff**, **expected output**, aur **recommendations** bana dunga!"
            )
        return {
            "assistant": JARVIS_NAME,
            "mode": "offline_assistant",
            "reply": reply,
            "analysis": None,
            "suggestions": [
                "Try Live Demo",
                "Open Code Doctor",
                "Browse Ollama & HF Models",
            ],
        }
