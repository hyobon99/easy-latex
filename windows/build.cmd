@echo off
setlocal
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
if defined RS_PYTHON goto custom
where py.exe >nul 2>&1
if errorlevel 1 goto fallback
py.exe -3.14 -c "import sys" >nul 2>&1
if errorlevel 1 goto check13
py.exe -3.14 -B "%~dp0..\tools\build.py" %*
goto finish
:check13
py.exe -3.13 -c "import sys" >nul 2>&1
if errorlevel 1 goto fallback
py.exe -3.13 -B "%~dp0..\tools\build.py" %*
goto finish
:custom
"%RS_PYTHON%" -B "%~dp0..\tools\build.py" %*
goto finish
:fallback
python.exe -B "%~dp0..\tools\build.py" %*
:finish
set "RET=%errorlevel%"
if not "%RET%"=="0" echo Build failed. Check the first error message above.
exit /b %RET%
