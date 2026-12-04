@echo off
rem Step 1 (extract) only, no checks and no menu. Run check.bat first to confirm the setup.
chcp 65001 >nul
set PYTHONUTF8=1
pushd "%~dp0"
set "VPY=.venv\Scripts\python.exe"

call :ask "Read this month's orders" "You type the month and year (MM/YYYY), then a window asks for the folder of this month's garnishment orders. Claude then reads every page and writes output\review.csv. An old review.csv is backed up first. This step costs API calls." || goto abort
rem Exit code 1 = Cancel in the window or a bad folder; the app already printed why.
"%VPY%" -m src.cli extract || goto abort

echo.
echo Done. Next: open output\review.csv, fill in status + reviewed_by for each row,
echo then run: .venv\Scripts\python.exe -m src.cli process
goto end

rem ---- helper: call :ask "title" "description"  -> errorlevel 1 if the user says N --
:ask
echo.
echo ==== %~1 ====
echo %~2
choice /c YN /m "Continue"
if errorlevel 2 exit /b 1
exit /b 0

:abort
echo Stopped. Nothing else was run.
:end
popd
pause
