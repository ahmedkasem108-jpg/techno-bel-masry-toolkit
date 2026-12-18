@echo off
chcp 65001 >nul 2>&1
setlocal EnableExtensions
title Techno Maker - Setup
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "HERE=%~dp0"
if "%HERE:~-1%"=="\" set "HERE=%HERE:~0,-1%"
cd /d "%HERE%"
echo.
echo  ==================================================
echo   Techno Maker - Setup
echo  ==================================================
echo.
if not exist "%HERE%\tools\setup_techno_maker.py" goto NOSCRIPT
set "PY="
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto HAVEPY
python -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto HAVEPY
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto HAVEPY
echo.
echo  Python 3 was not found on this computer.
echo  Downloading Python 3.12 from python.org (about 26 MB) ...
set "PYEXE=%TEMP%\python-3.12.7-amd64.exe"
curl -L -s -o "%PYEXE%" https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe
if not exist "%PYEXE%" goto NOPYTHON
echo  Installing Python 3.12 for the current user only - no admin rights needed ...
start /wait "" "%PYEXE%" /quiet InstallAllUsers=0 PrependPath=0 Include_test=0 Include_launcher=1 Include_pip=1
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto HAVEPY
goto NOPYTHON
goto NOPYTHON
:HAVEPY
echo  Python: %PY%
echo.
%PY% "%HERE%\tools\setup_techno_maker.py" --tool "%HERE%"
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" goto OK
echo  --------------------------------------------------
echo  Setup stopped with an error. The reason is above
echo  and it is also saved in install-log.txt
echo  --------------------------------------------------
if exist "%HERE%\install-log.txt" start "" notepad "%HERE%\install-log.txt"
goto END
:OK
echo  --------------------------------------------------
echo  Setup finished successfully.
echo  --------------------------------------------------
:END
echo.
pause
exit /b %RC%
:NOSCRIPT
echo  ERROR: tools\setup_techno_maker.py was not found.
echo.
echo  Extract the whole ZIP into a new empty folder, then
echo  run install-techno-maker.bat from inside that folder.
echo.
pause
exit /b 1
:NOPYTHON
echo  ERROR: Python 3 was not found on this computer.
echo.
echo  Opening the Python download page and the Arabic guide...
start "" "https://www.python.org/downloads/windows/"
if exist "%HERE%\START-HERE.txt" start "" notepad "%HERE%\START-HERE.txt"
echo.
echo  Install Python 3.10 or newer, tick "Add python.exe to PATH",
echo  then run install-techno-maker.bat again.
echo.
pause
exit /b 2
