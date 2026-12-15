@echo off
rem ============================================================
rem  Install / repair dependencies (safe to run any time)
rem ============================================================
title Yuketang PPT Downloader - setup
cd /d "%~dp0"
call "%~dp0_env.bat"
if errorlevel 1 goto :end

echo [1/2] Python : %YXKT_PY%
echo [1/2] Updating packages, please wait ...
"%YXKT_PY%" -m pip install --disable-pip-version-check --upgrade -r "%~dp0requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 (
  echo [warn] Mirror failed, trying default index ...
  "%YXKT_PY%" -m pip install --disable-pip-version-check --upgrade -r "%~dp0requirements.txt"
)
echo.
echo [2/2] Done. Close this window and start  Yuketang-UI.bat
echo.

:end
pause
