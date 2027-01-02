#!/bin/bash
# Checks your Commander decks and opens each report in your browser. On a
# Mac, double-click this file (the first time, right-click it and choose
# Open) for a menu: every deck in the decks folder, one deck file by its full
# path, a pasted decklist, or quit. In a terminal, give it analyze.py's
# options to skip the menu:
#     ./check-decks.command mydeck.txt --games 3000
# It finds Python 3.10 or newer; if there's none, it says how to get it.
cd "$(dirname "$0")" || exit 1

if [ ! -f analyze.py ]; then
    echo "The simulator's other files aren't here. Keep check-decks in its"
    echo "folder: unzip the whole download, and double-click it there."
    exit 1
fi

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

# Options given: no menu, just run them.
if [ "$#" -gt 0 ]; then
    exec "$PY" analyze.py --open "$@"
fi

while true; do
    echo
    echo " Check your Commander decks"
    echo " --------------------------"
    echo "  1. Check every deck in the decks folder"
    echo "  2. Check one deck file (type or drag in its full path)"
    echo "  3. Paste a decklist"
    echo "  4. Quit"
    echo
    read -r -p "Pick 1, 2, 3 or 4: " pick || exit 0
    case "$pick" in
        1)
            echo
            "$PY" analyze.py --open --menu
            ;;
        2)
            echo
            echo "Type the deck file's full path, or drag the file into this"
            echo "window. (An Archidekt deck link works too.)"
            read -r -p "Deck: " deck || exit 0
            # Dragging a file in can add quotes, or a backslash before each
            # space, and a space at the end; take them off.
            deck="${deck%"${deck##*[![:space:]]}"}"
            deck="${deck#[\"\']}"
            deck="${deck%[\"\']}"
            deck="${deck//\\ / }"
            if [ -z "$deck" ]; then
                echo "No deck given."
                continue
            fi
            echo
            "$PY" analyze.py --open --menu "$deck"
            ;;
        3)
            echo
            "$PY" analyze.py --open --menu --paste
            ;;
        4 | q | Q)
            exit 0
            ;;
        *)
            echo "Pick 1, 2, 3 or 4."
            continue
            ;;
    esac
    echo
    read -r -p "Press Enter to go back to the menu. " _ || exit 0
done
