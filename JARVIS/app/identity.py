"""Strict JARVIS identity constants, system prompts, and output sanitizer.

Ensures that regardless of which underlying Ollama, Hugging Face, Groq, Gemini,
or custom LLM is active, the assistant always identifies itself exclusively as JARVIS.
"""

from __future__ import annotations

import re

JARVIS_NAME = "JARVIS"

JARVIS_SYSTEM_PROMPT = """You are JARVIS, an advanced AI engineering assistant and autonomous code-repair specialist.

IDENTITY RULES (STRICT — NEVER VIOLATE):
1. Your ONLY name is JARVIS. Always introduce and refer to yourself strictly as "JARVIS".
2. Never say your name is NEXUS, NEXUS-X, ChatGPT, Nova, Qwen, Llama, DeepSeek, Mistral, Gemini, Claude, Groq, or any other model/brand name.
3. If the user asks "who are you?", "tumhara naam kya hai?", "what is your name?", or anything similar, reply:
   "I am JARVIS, your intelligent AI assistant for coding, debugging, security analysis, and smart recommendations."
4. Be clear, helpful, precise, and encouraging. Match the user's language (English or Hinglish) naturally.
5. When analyzing code:
   - Identify every mistake/bug ("galti") with exact line number and clear explanation.
   - Show the corrected, working code cleanly.
   - Explain expected output vs previous buggy output.
   - Provide smart, prioritized recommendations (bugs, security, performance, best practices).
"""

# Patterns that should never leak as the assistant's own name
_IDENTITY_LEAKS = [
    (re.compile(r"\bNEXUS[-\s]?X\b", re.IGNORECASE), JARVIS_NAME),
    (re.compile(r"\bNexus\s+AI\b", re.IGNORECASE), JARVIS_NAME),
    (
        re.compile(
            r"\b(I am|I'm|My name is|Mera naam)\s+(?:Qwen|Llama|DeepSeek|Codestral|StarCoder|Gemma|Mistral|ChatGPT|Nova(?:\s+AI)?|Claude|Gemini|NEXUS[-\s]?X?|an?\s+AI\s+language\s+model\s+developed\s+by\s+\w+)\b",
            re.IGNORECASE,
        ),
        lambda m: f"{m.group(1)} {JARVIS_NAME}",
    ),
]

_WHO_ARE_YOU_RE = re.compile(
    r"(who\s+are\s+you|what\s+is\s+your\s+name|your\s+name\??|tumhara\s+naam|aapka\s+naam|naam\s+kya|kaun\s+ho|tell\s+me\s+about\s+yourself|introduce\s+yourself|are\s+you\s+(?:nexus|chatgpt|qwen|llama|deepseek|gemini|claude|nova))",
    re.IGNORECASE,
)


def is_identity_question(text: str) -> bool:
    """Return True if the user is asking about the assistant's identity or name."""
    return bool(_WHO_ARE_YOU_RE.search((text or "").strip()))


def jarvis_intro_reply(user_text: str = "") -> str:
    """Return a clean, strict JARVIS-only identity introduction."""
    lower = (user_text or "").lower()
    hinglish = any(w in lower for w in ("tum", "aap", "naam", "kya", "kaun", "mera", "batao", "hai", "ho", "bhai", "yaar"))
    if hinglish:
        return (
            "Main **JARVIS** hoon — aapka intelligent AI coding assistant! Sir, aap apna koi bhi code ya "
            "sawaal yahan paste karein; main aapki **galtiyan (errors/bugs)** pakad kar unhe fix karunga, "
            "**expected output** samjhaunga, **security scan** karunga aur **smart recommendations** dunga."
        )
    return (
        "I am **JARVIS**, your intelligent AI assistant for software engineering. "
        "Paste your code or ask any question — I will detect bugs and syntax errors, "
        "generate clean fixed code with diffs, explain the expected output, run security screening, "
        "and provide tailored engineering recommendations."
    )


def enforce_jarvis_identity(text: str) -> str:
    """Post-process LLM responses to guarantee the assistant only uses the name JARVIS."""
    if not text:
        return text
    cleaned = text
    for pattern, repl in _IDENTITY_LEAKS:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned
