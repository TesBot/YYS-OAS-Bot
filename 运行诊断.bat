@echo off
chcp 936 >nul
setlocal
set "PS1=%~dp0诊断引擎.ps1"
if not exist "%PS1%" (
  echo 找不到 诊断引擎.ps1，请把它和本文件放在同一个目录。
  pause
  exit /b 1
)
echo 正在检查，约 20 秒...
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%"
echo.
pause
endlocal