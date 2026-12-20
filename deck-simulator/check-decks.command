#!/bin/bash
# Checks every deck in the decks folder and opens each report in your
# browser. On a Mac, double-click this file (the first time, right-click it
# and choose Open). In a terminal, it takes analyze.py's options:
#     ./check-decks.command mydeck.txt --games 3000
# It finds Python 3.10 or newer; if there's none, it says how to get it.
cd "$(dirname "$0")" || exit 1

# Runs Python 3.10 or newer?
new_enough() {
    "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1
}

PY=""
# "py" last: Git Bash on Windows, where "python" may be the Microsoft Store
# stand-in.
for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 \
    python3 python py; do
    found="$(command -v "$candidate" 2>/dev/null)" || continue
    # On a Mac without the command line tools, /usr/bin/python3 only opens
    # a dialog offering to install them (and their Python is 3.9).
    if [ "$found" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] &&
        ! xcode-select -p >/dev/null 2>&1; then
        continue
    fi
    if new_enough "$found"; then
        PY="$found"
        break
    fi
done

if [ -z "$PY" ]; then
    echo
    echo "This needs Python 3.10 or newer, and none was found."
    if [ "$(uname)" = Darwin ]; then
        echo "Get it from https://www.python.org/downloads/macos/ (or, with"
        echo "Homebrew: brew install python), then double-click this again."
        [ -z "$CI" ] && open https://www.python.org/downloads/macos/
    else
        echo "Install it with your package manager (for example:"
        echo "sudo apt install python3), or from https://www.python.org/downloads/"
    fi
    exit 1
fi

exec "$PY" analyze.py --open "$@"
