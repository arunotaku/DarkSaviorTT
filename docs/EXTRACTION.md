# Extraction and generation (EXTRACT / GENERATE)

Code: `python/reference.py` (reference disc, Japanese restorations), `python/commandes.py` (`extraire`, `exporter`, `generer`, `Preparation`), `python/memoire.py` (placement), `python/xdelta.py`. The reference modes and the dumps are described in the README ("Dumps").

## Extraction (EXTRACT FROM... or `python python\dstrad.py extract`)

1. Builds the reference disc in memory from the dumps (nothing is written to a "reference" folder). The base disc is the USA or the European one, recognized by the area symbols of its header (`Disque.famille`: "JTU" USA, "E" Europe, "J" Japan; a Japanese disc as the base is refused). The SHA-1 of the base and JP track 1 is compared to `SHA1_CONNUS` (`reference.py`): a different hash only gives a `[WARNING]`.
2. Exports `ASSETS\`: creates the missing JSON, font and image files; updates the existing ones without losing `traduction` or `note`.
3. Running it again rewrites every `original` field from the ROM. If an `original` changed, its note gets `[ORIGINAL CHANGED]` (once). The dumps chosen in the interface are remembered in `ds_trad_session.json` and reused by GENERATE.

## European disc

Every position written in the code (offsets, RAM addresses, zones) is that of the US disc. `memoire.ici(file, offset)` gives it on the disc being processed (`memoire.FAMILLE`, set by `Rom` and by `reference.construire`); `memoire.DECALAGES` holds the segments measured by aligning the US and European files:

| File | European disc |
|---|---|
| PROGRAM.004 | 0x0000-0x0FDA same place; 0x0FDA-0x1008 rewritten; 0x1008-0x413E -4; 0x413E-0x4600 rewritten; 0x4600-0x27000 -80 (character table, fonts, fight images, notebook, names table, Yes/No, trees); 0x27000 (copy of PROGRAM.517) same place |
| PROGRAM.506 | start of the code rewritten (0x00D2-0x0A08), then +48 (main menu, save font) |
| 0BOOT.BIN | start of the code rewritten (0x0056-0x0F00), then +92 (title screen) |

The rewritten areas are code timed for 50 Hz; nothing of the tool is there (`ici` raises an error if a position falls in one). Pointers read from the files are already those of the disc and are used as they are. Every other file used by the tool is identical, or (dialogue banks 507 / 508 / 509 / 517) read through its own header. The English text of the banks is the US one except 26 messages (hyphens, a few words, 2 pauses `{13}`): the same `ASSETS\` project works for both discs.

PAL countdown (`reference.corriger_compte_pal`, every reference built from the European disc): the game logic runs once every 2 video frames, 30 times/s at 60 Hz and 25 times/s at 50 Hz (to be measured in game), with the same movements per logic frame. The European countdown counts in real time, which leaves fewer actions to the PAL player; it is corrected to run slower, with the USA values: one minute = 1800 logic frames (72 s at 50 Hz):
- PROGRAM.002 (counter 0x060FE14E, routine 0x0600D05C): 0x11C0 0x0BB6 -> 0x0E0E, 0x11C4 0x0BB8 -> 0x0E10, 0x11C6 and 0x107BE 0x05DC -> 0x0708;
- PROGRAM.004 (European display function 0x296140): literal 0x4324 0x51EB851F -> 0x44444445 and 18 instructions at 0x41C8, so that seconds = units / 60 and hundredths = (units % 60) * 100 / 60, as the USA function 0x29614C (checked by emulation of both functions).
The original bytes are checked before writing. The other European timings (fades of PROGRAM.004 0x0FDA-0x1008, script natives PROGRAM.003, credits PROGRAM.505, videos PROGRAM.531) stay as they are.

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
- "USA or Europe dump not found": choose the dumps in EXTRACT FROM... or put them in the tool folder.
- `legend_timing.json unreadable`: the JSON is broken (for example a character after the final brace). Fix the file; GENERATE does not start without it.

## xdelta patch

If a location is set (MISC tab, Browse), GENERATE creates an `.xdelta`: **base dump (USA or Europe track 1) -> translated track 1**, then reads it back to check that it gives exactly the translated track.
- Standard VCDIFF format, no compression: windows of about 1 MB, identical 2352-byte sectors copied (COPY), the others stored (ADD).
- Apply it **only to the track 1 it was made from** (`Dark Savior (USA) (Track 1).bin` or `Dark Savior (Europe) (Track 1).bin`). It does not work on any other ROM.
- The patch does not contain track 2.
