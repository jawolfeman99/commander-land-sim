@echo off
rem Checks every deck in the decks folder and opens each report in your
rem browser. Double-click this file, or run it with analyze.py's options:
rem     check-decks.bat mydeck.txt --games 3000
rem It finds Python 3.10 or newer (the "py" launcher first, then "python");
rem if there's none, it offers to install it with winget, after asking.
setlocal
cd /d "%~dp0"

set "PY="
call :try py -3
if not defined PY call :try python
if not defined PY call :try python3
if not defined PY goto no_python

%PY% analyze.py --open %*
set "CODE=%ERRORLEVEL%"
if not defined CI pause
exit /b %CODE%

rem Sets PY to the command given if it runs Python 3.10 or newer. Windows'
rem "python" stand-in (it only offers the Microsoft Store) fails this test.
:try
%* -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 set "PY=%*"
exit /b 0

:no_python
echo.
echo This needs Python 3.10 or newer, and none was found.
echo.
where winget >nul 2>&1
if errorlevel 1 goto manual
choice /m "Install Python 3.13 from python.org now (with winget)"
if errorlevel 2 goto manual
winget install --exact --id Python.Python.3.13 --scope user
if errorlevel 1 goto manual
echo.
echo Python is installed. Close this window and double-click check-decks again.
if not defined CI pause
exit /b 0

:manual
echo Get it from https://www.python.org/downloads/ and, in the installer,
echo tick "Add python.exe to PATH". Then double-click check-decks again.
start "" https://www.python.org/downloads/
if not defined CI pause
exit /b 1
