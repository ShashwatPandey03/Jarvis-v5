@echo off
setlocal EnableExtensions EnableDelayedExpansion
title JARVIS v5 - One-Click Setup & Launcher
chcp 65001 >nul 2>&1

cd /d "%~dp0"

echo ====================================================================
echo   JARVIS v5 : Local-First Agentic Code Repair
echo   Smart One-Click Setup ^(Python + Deps + Git + Docker + Ollama^)
echo ====================================================================
echo.

REM Ensure common Windows tool paths are visible in THIS session
call :add_to_path "%LocalAppData%\Programs\Python\Python312"
call :add_to_path "%LocalAppData%\Programs\Python\Python312\Scripts"
call :add_to_path "%LocalAppData%\Programs\Python\Python311"
call :add_to_path "%LocalAppData%\Programs\Python\Python311\Scripts"
call :add_to_path "%ProgramFiles%\Python312"
call :add_to_path "%ProgramFiles%\Python312\Scripts"
call :add_to_path "%ProgramFiles%\Python311"
call :add_to_path "%ProgramFiles%\Python311\Scripts"
call :add_to_path "%ProgramFiles%\Git\cmd"
call :add_to_path "%LocalAppData%\Programs\Git\cmd"
call :add_to_path "%ProgramFiles%\Docker\Docker\resources\bin"
call :add_to_path "%LocalAppData%\Programs\Docker\Docker\resources\bin"
call :add_to_path "%LocalAppData%\Programs\Ollama"
call :add_to_path "%ProgramFiles%\Ollama"

set "HAS_WINGET=0"
where winget >nul 2>&1
if not errorlevel 1 set "HAS_WINGET=1"

REM --------------------------------------------------------------------
REM [1/7] Python 3.11 / 3.12 / 3.13 check & auto-install
REM --------------------------------------------------------------------
echo [1/7] Checking Python...
set "PYTHON_CMD="
call :find_python

if defined PYTHON_CMD goto :python_ready

echo       Compatible Python ^(3.11-3.13^) not found.
if "%HAS_WINGET%"=="0" (
    echo [ERROR] winget is not available to auto-install Python.
    echo         Please install Python 3.12 from:
    echo         https://www.python.org/downloads/release/python-3129/
    echo         Check "Add python.exe to PATH" during setup, then run start.bat again.
    pause
    exit /b 1
)

echo       Installing Python 3.12 via winget...
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements --silent
call :add_to_path "%LocalAppData%\Programs\Python\Python312"
call :add_to_path "%LocalAppData%\Programs\Python\Python312\Scripts"
call :add_to_path "%ProgramFiles%\Python312"
call :add_to_path "%ProgramFiles%\Python312\Scripts"
call :find_python

if not defined PYTHON_CMD (
    echo [ERROR] Python installation could not be detected in this window.
    echo         Please close this window and run start.bat again, or install
    echo         Python 3.12 manually from https://www.python.org/downloads/
    pause
    exit /b 1
)

:python_ready
set "PY_VER=unknown"
%PYTHON_CMD% -c "import sys; print(sys.version.split()[0])" > "%TEMP%\jarvis_pyver.txt" 2>nul
if exist "%TEMP%\jarvis_pyver.txt" (
    set /p PY_VER=<"%TEMP%\jarvis_pyver.txt"
    del /q "%TEMP%\jarvis_pyver.txt" >nul 2>&1
)
echo       [OK] Python !PY_VER! already exists ^(%PYTHON_CMD%^). Skipping install.

REM --------------------------------------------------------------------
REM [2/7] Git check & auto-install (needed for GitHub clone/apply/rollback)
REM --------------------------------------------------------------------
echo.
echo [2/7] Checking Git...
where git >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%g in ('git --version 2^>nul') do set "GIT_VER=%%g"
    echo       [OK] !GIT_VER! already exists. Skipping install.
    goto :git_done
)

if "%HAS_WINGET%"=="1" (
    echo       Git not found. Installing Git via winget...
    winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements --silent
    call :add_to_path "%ProgramFiles%\Git\cmd"
    call :add_to_path "%LocalAppData%\Programs\Git\cmd"
    where git >nul 2>&1
    if not errorlevel 1 (
        echo       [OK] Git installed successfully.
        goto :git_done
    )
)
echo       [WARN] Git not installed. Sample repair works, but GitHub clone/rollback need Git.
echo              Download: https://git-scm.com/download/win

:git_done

REM --------------------------------------------------------------------
REM [3/7] Virtual environment (.venv) check & self-healing create
REM --------------------------------------------------------------------
echo.
echo [3/7] Checking Python virtual environment ^(.venv^)...
set "VENV_PY=.venv\Scripts\python.exe"
set "VENV_OK=0"

if exist "%VENV_PY%" (
    "%VENV_PY%" -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "VENV_OK=1"
    ) else (
        echo       [WARN] Existing .venv is broken or uses an incompatible Python version.
        echo       Recreating clean .venv...
        rmdir /s /q ".venv" >nul 2>&1
    )
)

if "%VENV_OK%"=="1" (
    echo       [OK] Virtual environment ^(.venv^) already exists. Skipping create.
    goto :venv_done
)

echo       Creating virtual environment ^(.venv^) using %PYTHON_CMD%...
%PYTHON_CMD% -m venv .venv
if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment ^(.venv^).
    echo         Make sure Python venv module is installed and folder is writable.
    pause
    exit /b 1
)
echo       [OK] Virtual environment ^(.venv^) created.

:venv_done
"%VENV_PY%" -m pip --version >nul 2>&1
if errorlevel 1 (
    echo       Bootstrapping pip inside .venv...
    "%VENV_PY%" -m ensurepip --upgrade
)

REM --------------------------------------------------------------------
REM [4/7] Python dependencies check & binary-preferred install
REM --------------------------------------------------------------------
echo.
echo [4/7] Checking Python dependencies...
"%VENV_PY%" -c "import fastapi, uvicorn, pydantic, dotenv, langgraph, langchain_core, langchain_ollama, faiss, numpy, httpx, pytest, cryptography" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] All core Python dependencies already exist. Skipping pip install.
    goto :deps_optional
)

echo       Installing/repairing Python dependencies from requirements.txt...
echo       ^(Using --prefer-binary so prebuilt Windows wheels install cleanly^)
"%VENV_PY%" -m pip install --upgrade pip setuptools wheel --prefer-binary --quiet
"%VENV_PY%" -m pip install --prefer-binary -r requirements.txt
if errorlevel 1 (
    echo       [WARN] First install attempt failed. Retrying with --no-cache-dir...
    "%VENV_PY%" -m pip install --no-cache-dir --prefer-binary -r requirements.txt
)
if errorlevel 1 (
    echo [ERROR] Python dependency installation failed.
    echo         Please verify your internet connection and that Python 3.12 is used.
    "%VENV_PY%" -c "import importlib.util; mods=['fastapi','uvicorn','pydantic','dotenv','langgraph','langchain_core','langchain_ollama','faiss','numpy','httpx','pytest','cryptography']; [print('  MISSING:',m) for m in mods if importlib.util.find_spec(m) is None]" 2>nul
    pause
    exit /b 1
)

"%VENV_PY%" -c "import fastapi, uvicorn, pydantic, dotenv, langgraph, langchain_core, langchain_ollama, faiss, numpy, httpx, pytest, cryptography" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Some packages failed to import after install.
    "%VENV_PY%" -c "import importlib.util; mods=['fastapi','uvicorn','pydantic','dotenv','langgraph','langchain_core','langchain_ollama','faiss','numpy','httpx','pytest','cryptography']; [print('  FAIL:',m) for m in mods if importlib.util.find_spec(m) is None]" 2>nul
    pause
    exit /b 1
)
echo       [OK] All core Python dependencies installed and verified.

:deps_optional
REM --------------------------------------------------------------------
REM [5/7] Configuration file (.env) & load key settings
REM --------------------------------------------------------------------
echo.
echo [5/7] Checking configuration ^(.env^)...
if exist ".env" (
    echo       [OK] Configuration file ^(.env^) already exists. Skipping copy.
) else (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo       [OK] Created .env from .env.example ^(default: local Ollama^).
    ) else (
        echo       [WARN] .env.example not found; using built-in defaults.
    )
)

set "AI_PROVIDER=ollama"
set "AI_MODEL=qwen2.5-coder:3b"
set "OLLAMA_BASE_URL=http://127.0.0.1:11434"
set "DOCKER_IMAGE=python:3.11-slim"

if exist ".env" (
    for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do (
        set "KEY=%%a"
        set "VAL=%%b"
        for /f "tokens=*" %%k in ("!KEY!") do set "KEY=%%k"
        if "!KEY!"=="AI_PROVIDER" if not "!VAL!"=="" set "AI_PROVIDER=!VAL!"
        if "!KEY!"=="AI_MODEL" if not "!VAL!"=="" set "AI_MODEL=!VAL!"
        if "!KEY!"=="OLLAMA_BASE_URL" if not "!VAL!"=="" set "OLLAMA_BASE_URL=!VAL!"
        if "!KEY!"=="DOCKER_IMAGE" if not "!VAL!"=="" set "DOCKER_IMAGE=!VAL!"
    )
)

REM Strip possible spaces and trailing slash around values
for /f "tokens=*" %%x in ("!AI_PROVIDER!") do set "AI_PROVIDER=%%x"
for /f "tokens=*" %%x in ("!AI_MODEL!") do set "AI_MODEL=%%x"
for /f "tokens=*" %%x in ("!OLLAMA_BASE_URL!") do set "OLLAMA_BASE_URL=%%x"
if "!OLLAMA_BASE_URL:~-1!"=="/" set "OLLAMA_BASE_URL=!OLLAMA_BASE_URL:~0,-1!"
for /f "tokens=*" %%x in ("!DOCKER_IMAGE!") do set "DOCKER_IMAGE=%%x"

REM Install optional cloud provider libs ONLY if user switched AI_PROVIDER
if /i "!AI_PROVIDER!"=="huggingface" call :ensure_optional_provider langchain_huggingface
if /i "!AI_PROVIDER!"=="groq" call :ensure_optional_provider langchain_groq
if /i "!AI_PROVIDER!"=="gemini" call :ensure_optional_provider langchain_google_genai

echo       Active Provider: !AI_PROVIDER!  ^|  Model: !AI_MODEL!  ^|  Sandbox: !DOCKER_IMAGE!

REM --------------------------------------------------------------------
REM [6/7] Docker Desktop CLI, Daemon & Sandbox Image
REM --------------------------------------------------------------------
echo.
echo [6/7] Checking Docker Desktop ^& sandbox image...
set "DOCKER_EXE="
where docker >nul 2>&1
if not errorlevel 1 (
    set "DOCKER_EXE=docker"
) else (
    if exist "%ProgramFiles%\Docker\Docker\resources\bin\docker.exe" (
        call :add_to_path "%ProgramFiles%\Docker\Docker\resources\bin"
        set "DOCKER_EXE=%ProgramFiles%\Docker\Docker\resources\bin\docker.exe"
    )
)

if defined DOCKER_EXE (
    echo       [OK] Docker CLI already exists. Skipping install.
    goto :docker_daemon
)

echo       Docker Desktop not found.
if "%HAS_WINGET%"=="1" (
    echo       Installing Docker Desktop via winget ^(this may take a few minutes^)...
    winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements
    call :add_to_path "%ProgramFiles%\Docker\Docker\resources\bin"
    if exist "%ProgramFiles%\Docker\Docker\resources\bin\docker.exe" (
        set "DOCKER_EXE=%ProgramFiles%\Docker\Docker\resources\bin\docker.exe"
        echo       [OK] Docker Desktop installed. ^(A Windows reboot or license accept may be needed once.^)
        goto :docker_daemon
    )
)
echo       [WARN] Docker Desktop could not be auto-installed.
echo              Install manually: https://www.docker.com/products/docker-desktop/
goto :docker_done

:docker_daemon
"%DOCKER_EXE%" info >nul 2>&1
if not errorlevel 1 (
    echo       [OK] Docker daemon is already running.
    goto :docker_image
)

set "DOCKER_APP="
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" set "DOCKER_APP=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not defined DOCKER_APP if exist "%LocalAppData%\Programs\Docker\Docker Desktop.exe" set "DOCKER_APP=%LocalAppData%\Programs\Docker\Docker Desktop.exe"

if not defined DOCKER_APP (
    echo       [WARN] Docker daemon is not running. Start Docker Desktop manually for sandbox tests.
    goto :docker_done
)

echo       Starting Docker Desktop and waiting for engine ^(up to 60s^)...
start "" "!DOCKER_APP!"
set /a WAIT_COUNT=0

:docker_wait_loop
timeout /t 3 /nobreak >nul
"%DOCKER_EXE%" info >nul 2>&1
if not errorlevel 1 (
    echo       [OK] Docker daemon is now running.
    goto :docker_image
)
set /a WAIT_COUNT+=1
if !WAIT_COUNT! GEQ 20 (
    echo       [WARN] Docker Desktop is still starting. Dashboard will open now;
    echo              click "Check Docker" once Docker Desktop finishes loading.
    goto :docker_done
)
goto :docker_wait_loop

:docker_image
"%DOCKER_EXE%" image inspect "!DOCKER_IMAGE!" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] Docker image !DOCKER_IMAGE! already exists. Skipping pull.
    goto :docker_done
)
echo       Pulling Docker sandbox image !DOCKER_IMAGE! ^(first time only^)...
"%DOCKER_EXE%" pull "!DOCKER_IMAGE!"
if errorlevel 1 (
    echo       [WARN] Failed to pull !DOCKER_IMAGE!. You can run: docker pull !DOCKER_IMAGE!
) else (
    echo       [OK] Docker image !DOCKER_IMAGE! is ready.
)

:docker_done

REM --------------------------------------------------------------------
REM [7/7] Ollama CLI, Service & AI Model
REM --------------------------------------------------------------------
echo.
echo [7/7] Checking Ollama ^& local AI model...
if /i not "!AI_PROVIDER!"=="ollama" (
    echo       [OK] AI_PROVIDER is !AI_PROVIDER! ^(cloud mode^). Skipping Ollama setup.
    goto :ollama_done
)

set "OLLAMA_EXE="
where ollama >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%o in ('where ollama 2^>nul') do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%o"
)
if not defined OLLAMA_EXE if exist "%LocalAppData%\Programs\Ollama\ollama.exe" (
    call :add_to_path "%LocalAppData%\Programs\Ollama"
    set "OLLAMA_EXE=%LocalAppData%\Programs\Ollama\ollama.exe"
)
if not defined OLLAMA_EXE if exist "%ProgramFiles%\Ollama\ollama.exe" (
    call :add_to_path "%ProgramFiles%\Ollama"
    set "OLLAMA_EXE=%ProgramFiles%\Ollama\ollama.exe"
)

if defined OLLAMA_EXE (
    echo       [OK] Ollama already exists. Skipping install.
    goto :ollama_service
)

echo       Ollama not found.
if "%HAS_WINGET%"=="1" (
    echo       Installing Ollama via winget...
    winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements --silent
    call :add_to_path "%LocalAppData%\Programs\Ollama"
    call :add_to_path "%ProgramFiles%\Ollama"
    if exist "%LocalAppData%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LocalAppData%\Programs\Ollama\ollama.exe"
    if not defined OLLAMA_EXE if exist "%ProgramFiles%\Ollama\ollama.exe" set "OLLAMA_EXE=%ProgramFiles%\Ollama\ollama.exe"
    if defined OLLAMA_EXE (
        echo       [OK] Ollama installed successfully.
        goto :ollama_service
    )
)
echo       [WARN] Ollama could not be auto-installed.
echo              Download manually: https://ollama.com/download
echo              Dashboard will still open ^(Sandbox Tester works without Ollama^).
goto :ollama_done

:ollama_service
"%VENV_PY%" -c "import urllib.request; urllib.request.urlopen('!OLLAMA_BASE_URL!/api/tags', timeout=2).read()" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] Ollama service is already running at !OLLAMA_BASE_URL!.
    goto :ollama_model
)

echo       Starting Ollama service...
start "Ollama Server" /min "!OLLAMA_EXE!" serve
set /a OWAIT=0

:ollama_wait_loop
timeout /t 2 /nobreak >nul
"%VENV_PY%" -c "import urllib.request; urllib.request.urlopen('!OLLAMA_BASE_URL!/api/tags', timeout=2).read()" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] Ollama service is now running.
    goto :ollama_model
)
set /a OWAIT+=1
if !OWAIT! GEQ 15 (
    echo       [WARN] Ollama service did not respond yet. Skipping model pull for now.
    echo              Later you can run: ollama pull !AI_MODEL!
    goto :ollama_done
)
goto :ollama_wait_loop

:ollama_model
"%VENV_PY%" -c "import json, urllib.request, sys; target=sys.argv[1].strip().lower(); data=json.loads(urllib.request.urlopen(sys.argv[2]+'/api/tags', timeout=4).read()); names=[m.get('name','').lower() for m in data.get('models',[])]; ok=any(n==target or (':' not in target and n.startswith(target+':')) or n==target+':latest' for n in names); raise SystemExit(0 if ok else 1)" "!AI_MODEL!" "!OLLAMA_BASE_URL!" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] Ollama model !AI_MODEL! already exists. Skipping pull.
    goto :ollama_done
)

echo       Pulling Ollama model !AI_MODEL! ^(first time only, ~1.9 GB for 3b^)...
"!OLLAMA_EXE!" pull "!AI_MODEL!"
if errorlevel 1 (
    echo       [WARN] Could not pull !AI_MODEL!. You can retry later: ollama pull !AI_MODEL!
) else (
    echo       [OK] Ollama model !AI_MODEL! is ready.
)

:ollama_done

REM --------------------------------------------------------------------
REM Launch JARVIS server & auto-open browser once healthy
REM --------------------------------------------------------------------
echo.
echo ====================================================================
"%VENV_PY%" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2).read()" >nul 2>&1
if not errorlevel 1 (
    echo   [OK] JARVIS is already running at http://127.0.0.1:8000
    echo   Opening browser...
    echo ====================================================================
    start "" http://127.0.0.1:8000
    exit /b 0
)

echo   Starting JARVIS v5 at http://127.0.0.1:8000
echo   Browser will open automatically when ready.
echo   Keep this window open while using JARVIS. Press Ctrl+C to stop.
echo ====================================================================
echo.

REM Open browser as soon as /api/health returns 200 (no premature connection-refused tab)
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 40;$i++){try{Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:8000/api/health' | Out-Null; Start-Process 'http://127.0.0.1:8000'; break}catch{Start-Sleep -Milliseconds 500}}"

"%VENV_PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000

echo.
echo JARVIS server stopped.
pause
exit /b 0

REM ====================================================================
REM Helper Subroutines
REM ====================================================================

:add_to_path
if "%~1"=="" exit /b 0
if not exist "%~1" exit /b 0
echo ;!PATH!; | findstr /i /c:";%~1;" >nul 2>&1
if errorlevel 1 set "PATH=%~1;!PATH!"
exit /b 0

:find_python
REM Prefer Python 3.12, then 3.11, then 3.13 (best prebuilt wheel support for faiss-cpu)
where py >nul 2>&1
if not errorlevel 1 (
    py -3.12 -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=py -3.12"
        exit /b 0
    )
    py -3.11 -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,11) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=py -3.11"
        exit /b 0
    )
    py -3.13 -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,13) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=py -3.13"
        exit /b 0
    )
)
where python >nul 2>&1
if not errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=python"
        exit /b 0
    )
)
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
    set "PYTHON_CMD="%LocalAppData%\Programs\Python\Python312\python.exe""
    exit /b 0
)
if exist "%LocalAppData%\Programs\Python\Python311\python.exe" (
    set "PYTHON_CMD="%LocalAppData%\Programs\Python\Python311\python.exe""
    exit /b 0
)
exit /b 0

:ensure_optional_provider
"%VENV_PY%" -c "import %~1" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] Optional provider %~1 already exists. Skipping install.
    exit /b 0
)
if exist "requirements-optional-providers.txt" (
    echo       Installing optional cloud provider dependencies...
    "%VENV_PY%" -m pip install --prefer-binary -r requirements-optional-providers.txt
)
exit /b 0
