# JARVIS v5 — Local-First Agentic Code Repair (Docker Sandbox Edition)

JARVIS is a local-first multi-agent software repair workbench built with **FastAPI**, **LangGraph**, **LangChain**, **Ollama (`qwen2.5-coder:3b`)**, **AST static security screening**, **SQLite history**, and **hardened Docker sandbox execution**.

## Architecture

```
Observer (Docker Baseline)
   └─▶ Investigator (LLM Root-Cause Hypothesis)
          └─▶ Repair Agent (Candidate Patch Generation)
                 └─▶ Critic (Diff & Signature Review)
                        └─▶ Security Agent (AST Allowlist Screening)
                               └─▶ Testing Agent (Hardened Docker Sandbox)
                                      └─▶ Supervisor (Select Minimal Passing Patch)
                                             └─▶ Human Approval (Re-Verify & Separate Export)
```

## Key Security Guarantees (Defense-in-Depth)

1. **No host fallback**: If Docker CLI, daemon, or `python:3.11-slim` is missing, execution stops with `DOCKER_UNAVAILABLE`. Candidate code never runs on the host machine.
2. **AST static screening before Docker**: Blocks syntax errors, disallowed imports (`os`, `subprocess`, `socket`, etc.), relative imports, dangerous calls (`eval`, `exec`, `open`, `__import__`, etc.), and dunder escapes (`__subclasses__`, `__globals__`, etc.).
3. **Hardened Docker flags**:
   - `--rm`
   - `--network none`
   - `--read-only`
   - `--cap-drop ALL`
   - `--security-opt no-new-privileges`
   - `--memory 512m` and `--memory-swap 512m`
   - `--cpus 1`
   - `--pids-limit 64`
   - `--user 65534:65534` (non-root)
   - `--tmpfs /tmp:rw,noexec,nosuid,size=64m`
   - Read-only workspace mount (`/workspace:ro`)
4. **Timeout & forced cleanup**: Timed-out containers are forcibly removed via `docker rm -f <name>` and staged temp folders are deleted in `finally`.
5. **Human approval gate**: Original `sample_app/calculator.py` is never overwritten. Approved patches are re-verified inside Docker and exported separately into `exports/` along with unified `.patch` and JSON report.

## v4 features

| Feature | Where |
|---|---|
| Multi-file repair; Python, JavaScript, TypeScript, Java, Go | `app/languages.py`, `app/projects.py` |
| Reflect-and-retry agent loop (`MAX_ITERATIONS`) | `app/engine.py` |
| FAISS memory of human-approved fixes | `app/fixmemory.py` |
| GitHub clone, issue input, draft PR | `app/gitops.py` |
| Git snapshot, apply, auto and manual rollback | `app/gitops.py` |
| gVisor / Firecracker via `SANDBOX_RUNTIME` (fails closed; not tested) | `app/sandbox.py` |
| Multi-bug benchmark: `python -m scripts.benchmark` | `benchmarks/` |

Limits: repositories must use stdlib-only tests (`unittest`, `node:test`, Java `*Test.java` with `main`,
`go test`) because the sandbox has no network and installs nothing. A repo with dependencies needs a
custom image (`DOCKER_IMAGE*`) and optionally `jarvis.json` `{"test_command": [...]}`. Screening for
non-Python code is pattern based; the container is the real boundary. The patched code runs in the same
process as its tests, so review every diff before approving.

## Quick Start

```bash
# 1. Virtual environment & dependencies
python3 -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Configure environment (defaults to local Ollama, zero paid API keys)
cp .env.example .env             # Windows: Copy-Item .env.example .env

# 3. Pull sandbox image & local model
docker pull python:3.11-slim
ollama pull qwen2.5-coder:3b

# 4. Verify provider & run automated tests
python -m scripts.check_provider
python -m pytest -q tests

# 5. Start dashboard
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

See [SETUP_HINGLISH.md](SETUP_HINGLISH.md) for detailed Windows PowerShell instructions.
