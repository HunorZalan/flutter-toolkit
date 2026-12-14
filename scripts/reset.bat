@echo off
rem flutter-toolkit - reset/restart the running server.
setlocal
set "TASK=FlutterToolkitServer"
set "PORT=8742"

echo Stopping task %TASK% (kills the whole process tree)...
schtasks /End /TN "%TASK%" >nul 2>&1

echo Freeing port %PORT%...
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do (
    taskkill /PID %%P /T /F >nul 2>&1
)
timeout /t 3 /nobreak >nul

schtasks /Query /TN "%TASK%" >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo Starting scheduled task %TASK%...
    schtasks /Run /TN "%TASK%"
) else (
    echo Scheduled task not found - start manually: ftk server
)

echo.
echo Press any key to close this window...
pause >nul
endlocal