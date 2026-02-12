@echo off
setlocal
set "DIR=%~dp0"
set "EXE=%DIR%bginfo_agent.exe"
set "TASKNAME=BGInfoAgent"

schtasks /Create /TN "%TASKNAME%" /TR "\"%EXE%\"" /SC ONLOGON /RL LIMITED /F
schtasks /Run /TN "%TASKNAME%"
echo [OK] Installed and started: %TASKNAME%
pause
endlocal
