@echo off
rem ============================================================
rem  Command line mode (same engine as the window, no GUI)
rem    yxkt.bat                        -> interactive wizard
rem    yxkt.bat courses                -> list courses
rem    yxkt.bat export --course 高数 --out D:\课件
rem ============================================================
title Yuketang PPT Downloader - CLI
cd /d "%~dp0"
call "%~dp0_env.bat"
if errorlevel 1 goto :err

if "%~1"=="" (
  "%YXKT_PY%" run.py
) else (
  "%YXKT_PY%" -m yxkt %*
)
echo.
pause
exit /b 0

:err
echo Startup failed, see the message above.
pause
exit /b 1
