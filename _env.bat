@echo off
rem ============================================================
rem  Shared bootstrap: make sure .venv exists and has the deps.
rem  On return:  YXKT_PY  = python.exe of the env (console)
rem              YXKT_PYW = pythonw.exe of the env (no console)
rem  Exit code 0 = ok, 8 = pip failed, 9 = no usable Python
rem ============================================================
set "YXKT_PY="
set "YXKT_PYW="
set "HERE=%~dp0"

if exist "%HERE%.venv\Scripts\python.exe" (
  set "YXKT_PY=%HERE%.venv\Scripts\python.exe"
  set "YXKT_PYW=%HERE%.venv\Scripts\pythonw.exe"
  exit /b 0
)

echo [setup] First run - preparing a private Python environment (needs internet, 1-3 min)
set "BASE="
call :probe py -3
if not defined BASE call :probe python
if not defined BASE call :probe "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined BASE call :probe "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined BASE call :probe "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined BASE call :probe "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
if not defined BASE call :probe "%ProgramFiles%\Python313\python.exe"
if not defined BASE call :probe "%ProgramFiles%\Python312\python.exe"
if not defined BASE call :probe "%ProgramFiles%\Python311\python.exe"
if not defined BASE call :probe "C:\Python311\python.exe"
if not defined BASE goto :nopython

echo [setup] Using %BASE%
%BASE% -m venv "%HERE%.venv"
if errorlevel 1 goto :fail
echo [setup] Installing packages ...
"%HERE%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%HERE%requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 (
  echo [setup] Mirror failed, trying default index ...
  "%HERE%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%HERE%requirements.txt"
  if errorlevel 1 goto :fail
)
set "YXKT_PY=%HERE%.venv\Scripts\python.exe"
set "YXKT_PYW=%HERE%.venv\Scripts\pythonw.exe"
echo [setup] Environment ready.
exit /b 0

:probe
if "%~2"=="" (
  "%~1" -c "import tkinter" >nul 2>nul
) else (
  %~1 %~2 -c "import tkinter" >nul 2>nul
)
if errorlevel 1 exit /b 1
if "%~2"=="" (set "BASE="%~1"") else (set "BASE=%~1 %~2")
exit /b 0

:nopython
echo.
echo [error] No usable Python found (needs tkinter for the window).
echo         Install Python 3.10+ from https://www.python.org/downloads/
echo         and keep the "tcl/tk and IDLE" option checked, then run this again.
echo.
exit /b 9

:fail
echo.
echo [error] Package installation failed.
echo         Check your network / turn off proxy tools, then retry.
echo         You can also try:  pip install -r requirements.txt
echo.
exit /b 8
