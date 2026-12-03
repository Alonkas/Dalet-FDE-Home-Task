@echo off
rem Check only: reports whether everything the app needs is ready. Installs and changes nothing.
chcp 65001 >nul
set PYTHONUTF8=1
pushd "%~dp0"
set FAIL=0
set "VPY=.venv\Scripts\python.exe"

echo.
echo ==== Environment ====
rem 1. Virtual environment with Python 3.13
if not exist "%VPY%" (
    echo [X] .venv is missing. Run run.bat to create it.
    set /a FAIL+=1
    goto env_file
)
"%VPY%" -c "import sys; sys.exit(sys.version_info[:2] != (3,13))" && (echo [OK] .venv Python 3.13) || (echo [X] .venv is not Python 3.13 & set /a FAIL+=1)

echo.
echo ==== Libraries (requirements.txt) ====
for /f "usebackq tokens=1,2 delims==" %%a in ("requirements.txt") do (
    "%VPY%" -c "import importlib.metadata as m, sys; sys.exit(m.version('%%a') != '%%b')" >nul 2>&1 && (echo [OK] %%a %%b) || (echo [X] %%a %%b missing or wrong version & set /a FAIL+=1)
)
"%VPY%" -c "import tkinter" >nul 2>&1 && (echo [OK] tkinter folder window) || (echo [X] tkinter missing - reinstall Python with Tcl/Tk & set /a FAIL+=1)

:env_file
echo.
echo ==== Settings (.env) ====
if not exist ".env" (
    echo [X] .env is missing. Copy .env.example to .env and fill it in.
    set /a FAIL+=1
    goto data
)
echo [OK] .env exists
rem Load .env without overriding variables already set in this window.
for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do if not defined %%a set "%%a=%%b"
if not defined ANTHROPIC_API_KEY (
    echo [X] ANTHROPIC_API_KEY is empty in .env
    set /a FAIL+=1
    goto data
)
echo [OK] ANTHROPIC_API_KEY is set
if not defined CLAUDE_MODEL set "CLAUDE_MODEL=claude-sonnet-5-5"
if not exist "%VPY%" goto data
rem Free call: checks the key works and the model name exists. No tokens are used.
"%VPY%" -c "import anthropic, os; anthropic.Anthropic().models.retrieve(os.environ['CLAUDE_MODEL'])" >nul 2>&1 && (echo [OK] API key accepted, model %CLAUDE_MODEL% available) || (echo [X] API call failed: bad key, unknown model %CLAUDE_MODEL%, or no internet & set /a FAIL+=1)

:data
echo.
echo ==== Data files (data\) ====
for %%f in ("data\עובדים.csv" "data\עיקולים_פעילים.csv") do (
    if exist %%f (echo [OK] %%~nxf) else (echo [X] %%~nxf missing & set /a FAIL+=1)
)
if exist "data\ריכוז צווים *.csv" (echo [OK] ריכוז צווים *.csv) else (echo [X] no "ריכוז צווים *.csv" in data & set /a FAIL+=1)
if exist "data\נוהל עיקולי שכר (עודכן *.pdf" (echo [OK] procedure PDF) else (echo [X] procedure PDF missing in data & set /a FAIL+=1)

echo.
if %FAIL%==0 (echo ALL CHECKS PASSED - the app is ready.) else (echo %FAIL% CHECK^(S^) FAILED - see [X] lines above.)
popd
pause
exit /b %FAIL%
