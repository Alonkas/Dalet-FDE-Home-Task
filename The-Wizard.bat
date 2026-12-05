@echo off
rem Same checks as run.bat (Python 3.13, .venv, packages, .env, API key; asks before installing),
rem then opens the wizard (one screen at a time) instead of the classic page.
call "%~dp0run.bat" --wizard
