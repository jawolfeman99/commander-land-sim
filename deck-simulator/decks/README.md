# Staging folder for your decks

Put your exported decklists here (`.txt`, `.dek` or `.csv` files), then run, from the `deck-simulator` folder:

```
python analyze.py
```

Every decklist in this folder is checked, one after another. Each deck's results go in a folder in `results/` (open
`report.html` there). It's named after the file, then the date and time of the check, so name the files after the deck:
`Atraxa.txt`, `Bumbleflower.txt`. Spaces and punctuation become underscores: `My Deck.txt` goes in
`results/My_Deck__2026_12_21_2204/`.

Your decklists and results stay on your computer: git ignores everything in this folder except this file, and the
whole `results/` folder.
