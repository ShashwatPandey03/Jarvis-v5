# JARVIS v5: Complete Local-First Setup Guide (Hinglish)

Ye guide tumhare **Windows laptop (PowerShell)** par JARVIS v5 ko **minimum/zero paid API keys** ke saath chalane ke liye banayi gayi hai.

---

## 1. Project Structure

| File / Folder | Kaam |
|---|---|
| `app/main.py` | FastAPI backend aur saare REST endpoints |
| `app/engine.py` | LangGraph 7-agent repair workflow + human approval export |
| `app/providers.py` | Ollama (local default) + Hugging Face / Groq / Gemini imports |
| `app/security.py` | AST static security screening (dangerous imports/calls block) |
| `app/sandbox.py` | Hardened Docker sandbox runner (no host fallback) |
| `app/memory.py` | Local SQLite repair history (`data/jarvis.db`) |
| `app/dashboard.html` | Browser workbench UI |
| `sample_app/` | Intentionally buggy `calculator.py` + `unittest` suite |
| `scripts/check_provider.py` | AI provider connection test CLI |
| `tests/` | Automated security, sandbox, engine/API aur live Docker tests |
| `exports/` | Human-approved patches alag files mein yahan save hongi |

---

## 2. Step-by-Step Windows Installation

### Quick Start (One-Click `start.bat`)
Ab manual setup ki zarurat nahi — bas `JARVIS` folder ke andar **`start.bat`** par double-click karo!

`start.bat` automatically check karta hai (jo cheez pehle se installed hai usko **`[OK] ... already exists`** likh kar skip kar deta hai aur aage badh jaata hai):
1. **Python 3.11–3.13** (`winget` se auto-install Python 3.12 agar missing/incompatible ho)
2. **Git** (`winget` se auto-install agar missing ho — GitHub clone/rollback ke liye)
3. **`.venv` Virtual Environment** (broken hone par auto-repair / recreate)
4. **Saari Python Dependencies** (`requirements.txt` `--prefer-binary` ke saath install + import verify)
5. **`.env` Config** (missing hone par `.env.example` se auto-create; cloud provider libs sirf zarurat padne par)
6. **Docker Desktop & Sandbox Image** (CLI install via `winget`, Docker Desktop auto-start, `python:3.11-slim` pull agar missing ho)
7. **Ollama & AI Model** (install via `winget`, service auto-start, `qwen2.5-coder:3b` ya `.env` ka `AI_MODEL` auto-pull agar missing ho)
8. **Server + Browser** (health check pass hote hi browser mein **http://127.0.0.1:8000** automatically open ho jaayega)

---

### Manual Setup (Optional)

### Step 1: Docker Desktop Start Karo
1. Docker Desktop install karo: https://www.docker.com/products/docker-desktop/
2. Docker Desktop open karo aur healthy hone do.
3. PowerShell mein verify karo:
```powershell
docker --version
docker info
docker pull python:3.11-slim
```

### Step 2: Python Environment & Dependencies
`JARVIS` folder mein PowerShell kholo:
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

> **Note:** Optional cloud providers (Hugging Face, Groq, Gemini) tabhi install karo jab unki zarurat ho:
> `python -m pip install -r requirements-optional-providers.txt`

### Step 3: Local AI Model (Free, Zero API Key)
1. Ollama install karo: https://ollama.com/download
2. Model download karo (~1.9 GB):
```powershell
ollama pull qwen2.5-coder:3b
ollama list
```
`.env` mein default already local Ollama set hai:
```env
AI_PROVIDER=ollama
AI_MODEL=qwen2.5-coder:3b
OLLAMA_BASE_URL=http://127.0.0.1:11434
LANGSMITH_TRACING=false
```

### Step 4: Optional Cloud API Keys (Sirf Backup Ke Liye)
| Service | Token / Key Link | `.env` Variable |
|---|---|---|
| Hugging Face | https://huggingface.co/settings/tokens | `HUGGINGFACEHUB_API_TOKEN` |
| Groq | https://console.groq.com/keys | `GROQ_API_KEY` |
| Google Gemini | https://aistudio.google.com/apikey | `GOOGLE_API_KEY` |

Ek time par sirf **ek** `AI_PROVIDER` select karo (`ollama`, `huggingface`, `groq`, ya `gemini`).

### Step 5: Model Connection Test
```powershell
python -m scripts.check_provider
```

### Step 6: Automated Tests Run Karo
```powershell
python -m pytest -q tests
```
Agar Docker daemon running hai aur `python:3.11-slim` pulled hai, toh **live Docker tests** bhi automatically pass honge!

### Step 7: Backend + Dashboard Start Karo
```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Browser mein kholo: **http://127.0.0.1:8000**

---

## 3. Working Kaise Verify Karein?

1. **Check Docker** dabao → `docker_ready: true` dikhna chahiye.
2. **Run Self-Test** dabao → `JARVIS sandbox running | uid=65534` return hoga.
3. **Check AI Connection** dabao → local Ollama model response dega.
4. **Run Baseline in Docker** dabao → `FAILED` aayega (intentional bugs confirm).
5. **Analyze & Repair** dabao → 7-agent pipeline chalegi, unsafe patches AST se reject honge, safe patches Docker mein test honge.
6. **Approve & Export Patch** dabao → passing patch dubara Docker mein verify hoke `exports/` folder mein alag `.py`, `.patch` aur `_report.json` ke roop mein save hoga. Original `sample_app/calculator.py` untouched rahega.
7. **Sandbox Tester** tab se bina Ollama chalaye bhi AST blocking (`os.system`, `eval`) aur Docker test execution directly check kar sakte ho.

---

## 4. v4 ke naye features kaise use karein

### Kaam kaise karta hai
```
Observer (tests Docker mein fail hote hain?)
  -> Investigator (root cause + memory se purane similar fixes)
  -> Repair Agent (1-5 patches)
  -> Critic (diff, signatures) -> Security (screening) -> Testing (Docker)
  -> koi pass nahi? Reflector error wapas LLM ko deta hai, dobara Repair (MAX_ITERATIONS tak)
  -> Supervisor -> Aap Approve -> Export -> Apply -> Rollback / Draft PR
```
"Agentic" hissa: system khud test result dekhta hai, apni galti se seekh kar retry karta hai, aur
purane approved fixes yaad rakhta hai. Faisla LLM ke daave se nahi, test se hota hai.

### Demo (Repositories tab)
1. `py_inventory` example choose karo, **Add Example**.
2. **Analyze & Repair Project** (Ollama chalna chahiye).
3. Diff padho, **Approve & Export**, phir **Apply to Workspace**, phir **Rollback**.

### Dusri languages ke liye images (ek baar)
```powershell
docker pull node:22-slim
docker pull eclipse-temurin:21-jdk
docker pull golang:1.24
```

### GitHub
- Public repo: URL paste karke **Clone**.
- Private repo ya draft PR: `.env` mein `GITHUB_TOKEN` (fine-grained; Contents + Pull requests write).
- PR ke liye repo par push access chahiye (fork support nahi hai).

### Apna local project
```powershell
python -m scripts.import_project C:\path\to\project
```

### Benchmark (model kitna accha hai)
```powershell
python -m scripts.benchmark --reference   # harness check, bina LLM
python -m scripts.benchmark               # aapke model ka score
```

## 5. Honest Limitations
- Sandbox mein network aur pip/npm install nahi hai; dependency wale repo ko custom Docker image chahiye.
- Python screening AST se hai; JS/TS/Java/Go screening pattern-based (kamzor) hai. Asli suraksha container hai.
- Patch wala code tests ke saath hi chalta hai, isliye approve karne se pehle diff zaroor padho.
- gVisor/Firecracker sirf Linux Docker par, runtime register karne ke baad. Ye test nahi hua.
- Fix memory default mein word-matching (hashing) hai. Better ke liye: `ollama pull nomic-embed-text`
  aur `.env` mein `EMBEDDING_MODEL=nomic-embed-text`.

## 6. Models aur context
| Laptop RAM | Model | Command |
|---|---|---|
| 8 GB | qwen2.5-coder:1.5b | `ollama pull qwen2.5-coder:1.5b` |
| 8-16 GB | qwen2.5-coder:3b (default) | `ollama pull qwen2.5-coder:3b` |
| 16 GB+ | qwen2.5-coder:7b | `ollama pull qwen2.5-coder:7b` |

Model badalne ke liye `.env` mein `AI_MODEL=` badlo. Context `OLLAMA_NUM_CTX=8192` hai; "too large" error aaye
to 16384 karo. `ollama ps` se check karo. Slow ho to `AI_TIMEOUT_SECONDS=300`.
