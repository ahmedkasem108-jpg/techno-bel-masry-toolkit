@echo off
setlocal
title Techno Maker - setup
set "HERE=%~dp0"
set "TOOL="
if exist "%HERE%renderer\package.json" set "TOOL=%HERE%"
if not defined TOOL if exist "%HERE%..\renderer\package.json" set "TOOL=%HERE%..\"
if not defined TOOL if exist "%HERE%..\..\renderer\package.json" set "TOOL=%HERE%..\..\"
if not defined TOOL call :scan "%USERPROFILE%\Downloads"
if not defined TOOL call :scan "%USERPROFILE%\Desktop"
if not defined TOOL call :scan "%USERPROFILE%\Documents"
if not defined TOOL goto notfound
if "%TOOL:~-1%"=="\" set "TOOL=%TOOL:~0,-1%"
if not exist "%HERE%techno_maker.py" goto nopy
set "PY=%TOOL%\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%TOOL%\.venv\Scripts\pythonw.exe"
if not exist "%PY%" goto novenv
"%PY%" "%HERE%techno_maker.py" --install --tool-dir "%TOOL%"
echo.
pause
exit /b 0

:scan
for /d %%D in ("%~1\techno-bel-masry-toolkit*") do if exist "%%D\renderer\package.json" set "TOOL=%%D\"
if defined TOOL exit /b 0
for /d %%D in ("%~1\*") do if exist "%%D\renderer\package.json" set "TOOL=%%D\"
if defined TOOL exit /b 0
for /d %%D in ("%~1\*") do for /d %%E in ("%%D\*") do if exist "%%E\renderer\package.json" set "TOOL=%%E\"
exit /b 0

:notfound
echo.
echo Tool folder not found.
echo Put this file next to the techno-bel-masry-toolkit folder (or inside it) and run it again.
echo.
pause
exit /b 1

:nopy
echo.
echo techno_maker.py is missing next to this file.
echo Keep install-techno-maker.bat and techno_maker.py in the same folder, then run it again.
echo.
pause
exit /b 1

:novenv
echo.
echo Found the tool folder, but its .venv python is missing:
echo   %TOOL%
echo Extract the toolkit ZIP again (the .venv folder must be inside it), then run this file.
echo.
pause
exit /b 1
