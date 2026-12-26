"""Tests for JARVIS v5: identity guard, Code Doctor, model catalog, and API endpoints."""

from fastapi.testclient import TestClient

from app.doctor import analyze_code, jarvis_chat
from app.identity import enforce_jarvis_identity, is_identity_question
from app.main import app


client = TestClient(app)


def test_identity_guard_strict_jarvis():
    assert is_identity_question("Tumhara naam kya hai?")
    assert is_identity_question("Who are you?")
    assert is_identity_question("Are you NEXUS-X?")
    assert enforce_jarvis_identity("Hello! I am NEXUS-X, also known as I am Qwen.") == "Hello! I am JARVIS, also known as I am JARVIS."

    reply = jarvis_chat("Tumhara naam kya hai?")
    assert reply["assistant"] == "JARVIS"
    assert "JARVIS" in reply["reply"]
    assert "NEXUS" not in reply["reply"].upper()


def test_code_doctor_python_bugs_and_autofix():
    buggy = """def multiply(a, b):
    return a + b

def calculate_total(price, quantity, discount_pct=0.0):
    subtotal = price - quantity
    return subtotal

def safe_divide(a, b):
    return a / b
"""
    res = analyze_code(buggy, language="python", use_ai=False)
    assert res["assistant"] == "JARVIS"
    assert res["issues_count"] >= 3
    rules = {i["rule"] for i in res["issues"]}
    assert "LOGIC_WRONG_OPERATOR" in rules
    assert "LOGIC_SUBTOTAL_BUG" in rules
    assert "ZERO_DIVISION_RISK" in rules
    assert "return a * b" in res["fixed_code"]
    assert "price * quantity" in res["fixed_code"]
    assert "if b == 0:" in res["fixed_code"]
    assert res["diff"]
    assert res["recommendations"]
    assert res["recommended_models"]


def test_code_doctor_python_syntax_autofix():
    res = analyze_code("def hello(name)\n    print 'hi'\n", use_ai=False)
    assert res["issues_count"] >= 1
    assert "def hello(name):" in res["fixed_code"]


def test_code_doctor_js_and_security():
    js_res = analyze_code("var d = 0.1;\nfunction total(price, quantity) {\n  if (quantity == 0) return 0;\n  return (price - quantity) * (1 + d);\n}\n", use_ai=False)
    assert js_res["language"] == "javascript"
    assert js_res["issues_count"] >= 2

    sec_res = analyze_code("import os\neval('1+1')\n", language="python", use_ai=False)
    assert any(i["rule"].startswith("SECURITY_") for i in sec_res["issues"])


def test_api_endpoints_and_static_assets():
    assert client.get("/api/health").json()["app"] == "JARVIS"
    assert client.get("/api/system/status").status_code == 200
    assert client.get("/").status_code == 200

    for img in ("jarvis-hud.jpeg", "jarvis-avatar.jpeg", "jarvis-light-orb.jpg", "jarvis-core-stack.jpg"):
        r = client.get(f"/static/images/{img}")
        assert r.status_code == 200 and len(r.content) > 5000

    models_resp = client.get("/api/models")
    assert models_resp.status_code == 200
    data = models_resp.json()
    providers = {m["provider"] for m in data["catalog"]}
    assert {"ollama", "huggingface", "groq", "gemini"}.issubset(providers)

    sel = client.post("/api/models/select", json={"provider": "ollama", "model": "qwen2.5-coder:7b"})
    assert sel.status_code == 200
    assert sel.json()["active"]["model"] == "qwen2.5-coder:7b"

    an = client.post("/api/analyze", json={"code": "def f(a, b):\n    return a / b\n", "use_ai": False})
    assert an.status_code == 200
    assert an.json()["assistant"] == "JARVIS"

    chat = client.post("/api/chat", json={"message": "Who are you?"})
    assert chat.status_code == 200
    assert "JARVIS" in chat.json()["reply"]
