@echo off
rem Removes the run outputs and the review backups from output\ (everything except .gitkeep).
rem output\ is not in git; the November demo lives in docs\demo_output\. data\ (the inputs) is never touched.
rem Close the app first. Lists the files and asks before deleting.
chcp 65001 >nul
pushd "%~dp0"

echo Files in output\ to delete (run outputs + review backups):
set /a N=0
for /r output %%F in (*) do if /i not "%%~nxF"==".gitkeep" (
    echo   %%F
    set /a N+=1
)
if %N%==0 (
    echo   none. output\ is already clean.
    goto end
)
echo.
choice /c YN /m "Delete these %N% files"
if errorlevel 2 goto abort
for /d %%D in (output\*) do rd /s /q "%%D"
for %%F in (output\*) do if /i not "%%~nxF"==".gitkeep" del /q "%%F"
echo [OK] Deleted. output\ holds only .gitkeep.
goto end

:abort
echo Stopped. Nothing was deleted.
:end
popd
pause
