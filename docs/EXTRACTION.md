# Extraction and generation (EXTRACT / GENERATE)

Code: `python/reference.py` (reference disc, Japanese restorations), `python/commandes.py` (`extraire`, `exporter`, `generer`, `Preparation`), `python/memoire.py` (placement), `python/xdelta.py`. The reference modes and the dumps are described in the README ("Dumps").

## Extraction (EXTRACT FROM... or `python python\dstrad.py extract`)

1. Builds the reference disc in memory from the dumps (nothing is written to a "reference" folder). The SHA-1 of the US and JP track 1 is compared to `SHA1_CONNUS` (`reference.py`): a different hash only gives a `[WARNING]`.
2. Exports `ASSETS\`: creates the missing JSON, font and image files; updates the existing ones without losing `traduction` or `note`.
3. Running it again rewrites every `original` field from the ROM. If an `original` changed, its note gets `[ORIGINAL CHANGED]`. The dumps chosen in the interface are remembered in `ds_trad_session.json` and reused by GENERATE.

Exported files: `misc.json`, `main_menu.json`, `mini_game.json`, `sound_test.json`, `script\PROGRAM.507/508/509/517.json`, `script\PROGRAM.505.json` (end credits), `charset.json`, the 5 fonts (including `fonts_credits.png`), and the image folders `title\`, `intro\`, `legend\` (with `legend_timing.json`), `fight\`, `gameover\`, `minigame\`, `names\`, `notebook\`. Some texts of the game are images (title, intro, legend, fight, Game Over): they are never in a JSON.

## Generation (GENERATE or `python python\dstrad.py generate`)

1. Builds the reference disc in memory (a few seconds), including the Japanese restorations of the uncensored mode (`reference.restaurer_censure`).
2. `Preparation.executer()`: for each text source (dialogues, misc, main menu, Sound Test, mini-game, end credits), reads the original, loads the JSON, converts and prepares the data. A text in error gives a `[WARNING]` and keeps the original.
3. Fonts (`polices.importer`), then images (`images.importer`).
4. Placement (`memoire.py`): what overflows is moved to free zones and the pointers are fixed. A table gives the room left.
5. Single write: the modified files are copied into the image (EDC/ECC recomputed), written through `.tmp` and then renamed. An error at any step = **no ROM written**.
6. Output in `out\`: `Dark Savior Translated.cue`, track 1, and track 2 when the dumps have one (copied once). The cue file is built in Python.

Check without writing: `python python\dstrad.py check` (everything except the write; about 10 to 20 seconds). Run it in the foreground: in the background its output can be lost.

Frequent errors:
- "Cannot write ...": the BIN is open in the emulator. Close the game.
- "US dump not found": choose the dumps in EXTRACT FROM... or put them in the tool folder.
- `legend_timing.json unreadable`: the JSON is broken (for example a character after the final brace). Fix the file; GENERATE does not start without it.

## xdelta patch

If a location is set (MISC tab, Browse), GENERATE creates an `.xdelta`: **US dump (track 1) -> translated track 1**, then reads it back to check that it gives exactly the translated track.
- Standard VCDIFF format, no compression: windows of about 1 MB, identical 2352-byte sectors copied (COPY), the others stored (ADD).
- Apply it **only to `Dark Savior (USA) (Track 1).bin`**. It does not work on any other ROM, including the PAL one.
- The patch does not contain track 2.
