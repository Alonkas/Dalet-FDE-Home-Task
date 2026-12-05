@echo off
rem Checks prerequisites (Python 3.13, .venv, packages, .env), asks before installing, then runs the app.
chcp 65001 >nul
set PYTHONUTF8=1
pushd "%~dp0"

rem ---- 1. Python 3.13 -------------------------------------------------------
if exist ".venv\Scripts\python.exe" goto venv_ok
set "PY="
py -3.13 --version >nul 2>&1 && set "PY=py -3.13"
if not defined PY python -c "import sys; sys.exit(sys.version_info[:2] < (3,13))" >nul 2>&1 && set "PY=python"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe""
if defined PY goto python_ok

echo [X] Python 3.13 is not installed.
choice /c YN /m "Install Python 3.13 now with winget"
if errorlevel 2 goto abort
winget install -e --id Python.Python.3.13
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set "PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe""
    goto python_ok
)
echo Python installed, but this window cannot see it yet. Close it and run run.bat again.
goto abort

:python_ok
echo [OK] Python found: %PY%

rem ---- 2. Virtual environment ------------------------------------------------
echo [X] Virtual environment .venv is missing.
choice /c YN /m "Create .venv now"
if errorlevel 2 goto abort
%PY% -m venv .venv || goto fail

:venv_ok
set "VPY=.venv\Scripts\python.exe"
echo [OK] .venv

rem ---- 3. Packages -------------------------------------------------------------
"%VPY%" -c "import anthropic, pymupdf, pytest" >nul 2>&1 && goto deps_ok
echo [X] Required packages are missing (requirements.txt).
choice /c YN /m "Install them now with pip"
if errorlevel 2 goto abort
"%VPY%" -m pip install -r requirements.txt || goto fail
:deps_ok
echo [OK] Packages

rem ---- 4. .env -----------------------------------------------------------------
if exist ".env" goto env_ok
echo [X] .env is missing. Creating it from .env.example.
copy /y ".env.example" ".env" >nul || goto fail
:env_ok
echo [OK] .env

rem ---- 5. ANTHROPIC_API_KEY (step 1 calls Claude) ----------------------------------
:key_check
if defined ANTHROPIC_API_KEY goto key_ok
findstr /r /c:"^ANTHROPIC_API_KEY=..*" .env >nul && goto key_ok
echo [X] ANTHROPIC_API_KEY is empty in .env. Step 1 (Extract) cannot run without it.
choice /c YN /m "Open .env in Notepad to add the key"
if errorlevel 2 goto gui
notepad .env
goto key_check
:key_ok
echo [OK] ANTHROPIC_API_KEY

rem ---- 6. GUI: extract -> review -> process in the browser ----------------------------
rem The CLI still works on its own: python -m src.cli extract / process (see README).
:gui
echo.
"%VPY%" -m src.gui %*
goto end

:fail
echo [X] The last step failed. See the error above.
:abort
echo Stopped. Nothing else was run.
:end
popd
pause
