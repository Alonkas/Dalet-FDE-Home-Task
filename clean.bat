@echo off
rem Removes the run outputs and the review backups from output\ (everything except .gitkeep),
rem then restores the committed November demo output from git. data\ (the inputs) is never touched.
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
    echo   none.
    goto restore
)
echo.
choice /c YN /m "Delete these %N% files"
if errorlevel 2 goto abort
for /d %%D in (output\*) do rd /s /q "%%D"
for %%F in (output\*) do if /i not "%%~nxF"==".gitkeep" del /q "%%F"
echo [OK] Deleted.

:restore
git rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 (
    echo [!] git not found: the demo output was not restored.
    goto end
)
git checkout HEAD -- output || goto fail
echo [OK] Demo output restored from git (output\ = last commit).
goto end

:fail
echo [X] The last step failed. See the error above.
goto end
:abort
echo Stopped. Nothing was deleted.
:end
popd
pause
