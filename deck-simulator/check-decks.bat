@echo off
rem Checks your Commander decks and opens each report in your browser.
rem Double-click this file for a menu: every deck in the decks folder, one
rem deck file by its full path, a pasted decklist, or quit. In a command
rem window, give it analyze.py's options to skip the menu:
rem     check-decks.bat mydeck.txt --games 3000
rem It finds Python 3.10 or newer (the "py" launcher first, then "python");
rem if there's none, it offers to install it with winget, after asking.
setlocal
cd /d "%~dp0"

rem Double-clicked inside the .zip, Windows takes out this file alone.
if not exist analyze.py (
    echo The simulator's other files aren't here. If you opened the .zip, close
    echo it, right-click it, pick "Extract All", and double-click check-decks in
    echo the folder that makes.
    if not defined CI pause
    exit /b 1
)

set "PY="
call :try py -3
if not defined PY call :try python
if not defined PY call :try python3
if not defined PY goto no_python

rem Options given: no menu, just run them.
if not "%~1"=="" (
    %PY% analyze.py --open %*
    goto done
)

:menu
echo.
echo  Check your Commander decks
echo  --------------------------
echo   1. Check every deck in the decks folder
echo   2. Check one deck file (type or drag in its full path)
echo   3. Paste a decklist
echo   4. Quit
echo.
choice /c 1234 /n /m "Pick 1, 2, 3 or 4: "
if errorlevel 4 exit /b 0
if errorlevel 3 goto paste
if errorlevel 2 goto by_path
echo.
%PY% analyze.py --open --menu
goto again

:by_path
echo.
echo Type the deck file's full path, or drag the file into this window.
echo (An Archidekt deck link works too.)
set "DECK="
set /p "DECK=Deck: "
rem Dragging a file in adds quotes; take them off.
if defined DECK set "DECK=%DECK:"=%"
if not defined DECK (
    echo No deck given.
    goto menu
)
echo.
%PY% analyze.py --open --menu "%DECK%"
goto again

:paste
echo.
%PY% analyze.py --open --menu --paste
goto again

:again
echo.
pause
goto menu

:done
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
