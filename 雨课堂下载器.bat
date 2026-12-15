@echo off
rem ============================================================
rem  Yuketang courseware downloader - GUI launcher
rem  Double-click this file. Everything else is in the window.
rem ============================================================
title Yuketang PPT Downloader
cd /d "%~dp0"
call "%~dp0_env.bat"
if errorlevel 1 goto :err

start "" "%YXKT_PYW%" "%~dp0yxkt_gui.py"
exit /b 0

:err
echo.
echo Startup failed. Read the message above, then try again.
pause
exit /b 1
