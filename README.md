# DS Trad 1.1.9: Dark Savior (Saturn, US / Europe) translation tool

DS Trad lets you translate Dark Savior: the texts (dialogues, menus, names, Sound Test, mini-game) and the images (title screen, intro, legend, fight, Game Over, mini-game title, names under the portraits, notebook). It writes a translated disc image in `out\`.

## Requirements and start

- Python 3.8 or newer, with tkinter (included in the Windows installer).
- Pillow: `pip install pillow`.
- Start with `DS Trad.bat` (shows the errors) or double-click `DS_Trad.pyw` (no console).

## Folder contents

    DS Trad.bat          starts the interface
    DS_Trad.pyw          same, without console
    python\              the code of the tool (dstrad.py is the command line)
    ASSETS\              your translation project: everything you edit
    out\                 the translated ROM (created by GENERATE)
    ds_trad_session.json remembered session (last file, window size, dump paths)

`ASSETS\` contains:

    script\              dialogues: PROGRAM.507 / 508 / 509 / 517 .json; end credits: PROGRAM.505.json
    misc.json            names, items, equipment, places, options, Yes / No of the dialogues
    main_menu.json       save screen
    sound_test.json      Sound Test screen
    mini_game.json       hidden mini-game texts
    charset.json         letters of the 15 reassignable slots (see "Letters")
    fonts_script.png     dialogue font (8x15)
    fonts_menus.png      small font (8x12), messages starting with {0D}
    fonts_saves.png      main menu font (12x16)
    fonts_soundtest.png  Sound Test font (16x16)
    fonts_credits.png    end credits font (24x24, three alphabets and kana)
    title\               title screen images
    intro\               graphic texts of the introduction
    legend\              legend told over the frescoes, with legend_timing.json (display times)
    fight\               WINNER, fight inscriptions, results screen, CAPTURE CHANCE
    gameover\            Game Over screen
    minigame\            title image of the hidden mini-game
    names\               names under the portraits of the VS screen
    notebook\            notebook (X): page titles, tabs, DATA, JACK and OPTION pages

There is no reference folder: the reference disc is rebuilt in memory from your dumps each time it is needed.

## Dumps

Put the BIN tracks in the tool folder with these exact names (`.cue` files are ignored), or choose them anywhere in EXTRACT FROM...:

| Dumps | Reference disc |
|---|---|
| `Dark Savior (USA) (Track 1).bin` + `Dark Savior (Japan) (Track 1).bin` + `Dark Savior (Japan) (Track 2).bin` | **uncensored** (recommended) |
| `Dark Savior (USA) (Track 1).bin` + `Dark Savior (USA) (Track 2).bin` (command line) | **original US** |
| `Dark Savior (USA) (Track 1).bin` only (interface) | **US only**, no audio track. Fill the Track 2 field to keep the US audio. |

The European disc (PAL, English) works the same way: `Dark Savior (Europe) (Track 1).bin` (and `(Track 2).bin`) instead of the USA tracks, alone or with the Japanese dump. The disc is recognized by its header; the result is a European (PAL) disc. Its English text is the US one except 26 dialogue messages (EXTRACT marks them `[ORIGINAL CHANGED]` in a project extracted from the USA disc): the same `ASSETS\` project works for both discs. The game keeps its PAL speed, but its countdowns are corrected to run slower (one countdown second lasts 1.2 s on a 50 Hz display), so a PAL player has as much game time as a USA player.

The uncensored version takes from the Japanese dump: the cigarette pack, the Japanese music, the bar scenery (posters, bottles, neon signs, graffiti, Star of David), the J.City neon signs, the characters (Bunnies, wagon boss and its skull, female warrior, demon woman, schoolgirl) with their Japanese palettes, and the fight portraits of the wagon boss and of the schoolgirl, and the Japanese palette of the health bar portrait of GALLON.

## Workflow

1. **EXTRACT FROM...** (MISC tab, or `python python\dstrad.py extract`): builds the reference disc in memory and creates the missing files in `ASSETS\`. Translations already entered are kept. You can run it again at any time, for example after an update of the tool.
2. Translate in `ASSETS\`: the `traduction` field of the JSON files, and the PNG images. Use the interface or any editor.
3. **GENERATE** (MISC tab, or `python python\dstrad.py generate`): applies the project and writes `out\Dark Savior Translated.cue` with track 1 and, when the dumps have a track 2, track 2. The `out\` folder is self-contained (emulator or SD card).

To check without writing a ROM: `python python\dstrad.py check`.
To change the reference mode (for example after adding the Japanese dumps), run EXTRACT FROM... again. Translations are kept.

The ROM is written through a `.tmp` file and then renamed. If the BIN is open in the emulator, the write fails cleanly: close the game and run again. An error at any step writes no ROM at all, so always read the end of the log.

## Log

Each line starts with `[OK]`, `[WARNING]` (the ROM is generated, but something deserves a look) or `[ERROR]` (nothing is written). A JSON error gives the file, line, column and an excerpt. The memory section tells how much room is used and available in each zone.

## Texts

### Syntax

| In the JSON | Meaning |
|---|---|
| `\n` | line break |
| `{NOM:xx}` | inserts text no. xx (hexadecimal) of `misc.json` (`{NOM:02}` = Garian) |
| `{02}` / `{02}{07}` | wait for the button, then a new page (keeping the speaker); `{02}{07}` is typed with Ctrl+Enter or Shift+Enter |
| `{09}{xx}` | variable number |
| `{03}` / `{10}` | item name / price |
| `{13}{xx}` | pause: typing stops for 6 x (xx + 1) frames |
| `{14}c` | changes the typing "voice" (sound played while letters appear) |
| `{0D}` | switches to the small font (system messages, Snakebird menu) |
| `{XX}` | any other code: copy it as it is |

### Control codes

Verified in the game code (PROGRAM.004, character handler `0x294330`, window loop `0x293B34`; see `Dark Savior DS\docs\dialogues.md`). Codes 03, 04, 05, 06, 08, 09, 13 and 14 take **one parameter byte** that follows them (the game stores the code, then the next byte selects its action). That byte is not a code of its own: in `{13}{08}` the `{08}` is the pause length, not a separate code, and in `{07}{13}{10}` the `{10}` is a length (16), not the price.

| Code | Parameter | Effect |
|---|---|---|
| `{13}` | length `xx` (raw byte, shown as `{xx}`) | Pauses the text for **6 x (xx + 1) frames** (a counter in the window, decremented once per frame; the window flag `0x10` is set meanwhile). `{13}{01}` = 12 frames, `{13}{08}` = 54, `{13}{10}` = 102. Used for hesitations and dramatic beats (`Ugh...help....{13}{08}`), often at the end of a line. |
| `{14}` | one **printable character** `c`, whose game byte is the voice number (`{14}2` = voice 0x35) | Sets the sound played while letters are typed (written to `0x2A7172`, the same byte a speaker change `20xx` sets from the portrait). The sound plays on every other letter while the text is typed. `{14}` with a byte of 0 turns the voice off. Used for the mysterious voice (`"{14}2 The way to kill the evil...`). |
| `{10}` | none (as seen in the scripts) | Item price (preview: `9999`). Only when it is not the parameter of `{13}`/`{14}`. The handler for code 0x10 itself was not read. |
| `{03}` | item number (read from the table at `0x2FB008`) | Item name. In the scripts the byte after `{03}` is usually 0 and appears as `\n` (`{03}\n will cost you`): it is probably this parameter, not a line break (deduced from the handler; the dialogue preview still draws it as a line break). |
| `{09}` | variable byte | Number (preview: `999`). |
| `{02}` | none | Waits for a button press (arrow), then a new page. |
| `{07}` | none | New page (no wait if not preceded by `{02}`). |

Not verified: the exact duration of a frame in real time (assumed one per video frame, 60 Hz on NTSC), the conditions on the typed letter that skip the voice sound (the handler compares the letter to 52/53), and whether holding a button shortens a `{13}` pause (holding a button speeds the letters up, not checked for pauses).

Characters: A-Z a-z 0-9, space and `. , ! ? ' ( ) - " # + : ; = ° $ % & * / < >`, plus the letters of `charset.json`. The JSON field names (`traduction`, `original`, `note`, `textes`, `messages`, `choix`...) and the `{NOM:xx}` code are part of the file format: keep them.

System messages are duplicated in the 4 dialogue banks: translating one is enough, identical untranslated copies take the translation.

### Limits

Each text has a fixed room in the ROM. A text too long for its place is moved to free space automatically, and the log says so. Keep these in mind:

- **Dialogues**: a page is 4 lines. The preview shows the 5th line in red (outside the box).
- **`misc.json`**: descriptions have a narrow column (about 11 characters). `{0F}` in an item name is a line break in the menu: keep it. Yes / No and the `:` after a speaker's name are in the `choix` list at the end of the file.
- **`main_menu.json`**: `{I}` to `{V}` are Roman numerals of "Parallel": keep them.
- **`sound_test.json`**: the strings "0" to "9" are the counter: do not translate them.
- **`mini_game.json`**: the font has no accents, they are removed automatically (é becomes e). `\n` is not allowed in the small texts 11 to 17. Keep `%3d/%3d` in "Check".
- **`script\PROGRAM.505.json`** (end credits): see below.

### End credits (`script\PROGRAM.505.json`)

One file for the credits of every Parallel (PROGRAM.505, US version). One entry = one line of the credits, centered on the screen; no `\n`. The number of lines cannot change.

| In the JSON | Meaning |
|---|---|
| `{LARGE}` `{SMALL}` `{MEDIUM}` | alphabet of the letters that follow (`{LARGE}` at the start of each line): large letters (names), small italic (job titles), medium (company names) |
| space | the usual space of the current alphabet |
| `{+n}` / `{-n}` | space of n pixels / n pixels back (kerning). Optional in a translation |
| `{03}`...`{04}`, `{05}`...`{06}` | display codes of the game around job titles and unit names: keep them |
| `{XX}` | any other glyph of `fonts_credits.png` (kana, `{67}`-`{6E}` = the letters of the song title "TRUE MEMORIES") |

Characters in each alphabet: A-Z a-z 0-9 and `( ) / : © , . -` (plus `「 」` in large and small, `'` in medium). The credits font has no accents: they are replaced by the base letter (é becomes e), with an info line. A line is at most 352 pixels wide (the widest English line is 340): a wider line stays in English, with a `[WARNING]`. The preview shows the line with the colors of `fonts_credits.png` and its width.

Room: the English text fills its room in PROGRAM.505 (2 bytes per letter, 4 per space or `{+n}` / `{-n}`, 4 per line). If GENERATE reports "credits too long", shorten, or remove `{-n}` / `{+n}` codes: the original lines have 3,572 bytes of them, mostly in the names.

### Dialogue preview

The TEXTS tab shows the entry under the cursor as it will appear in the dialogue box, without touching the ROM. Enter the speaker in the "Speaker" field (a name or a `misc.json` number; empty for no speaker). The orange dotted line is the recommended edge: beyond it you get a `[WARNING]`, and after the screen edge the text is red. Variables are shown with fixed values (`{09}` = 999, `{03}` = Objet, `{10}` = 9999).

## Fonts and letters

The game has no accents. A letter takes the place of a symbol the game never displays: there are **15 such slots** (2E `$`, 30 `&`, 3C `<`, 3E `>`, 40 `@`, 5B-60 `[ \ ] ^ _` and the backtick, 7B-7E `{ | } ~`). By default they hold the French letters: é è ê ë à ç, ô ù î û, and â in the dialogues only. **Any slot can take another letter**, for example for Spanish (á é í ó ú ñ ü ¿ ¡).

`ASSETS\charset.json` has one line per slot:

    "2E": {"char": "¿", "base": "?", "fonts": ["script", "menus", "saves", "soundtest"]}

- `char`: the letter you type in the texts (empty = unused). Never the same letter in two slots.
- `base`: the original letter whose drawing pre-fills the cell.
- `fonts`: `script` (dialogues), `menus` (`{0D}` messages), `saves` (main menu), `soundtest`.

To add a letter: set it in the FONTS tab (or in `charset.json`), run EXTRACT FROM..., draw the letter in the font sheet (or use "Import PNG..." in the FONTS tab), then GENERATE. The log line `fonts_script.png: N glyph(s) modified` confirms it.

`fonts_credits.png` (end credits) has no slot: its codes are its own (see "End credits"), and every cell can be redrawn. Colors 1 (bottom, pale green) to 9 (top, dark green), 10-13 smoothing, 14 outline; the on-screen colors are approximate (the palette is not in the file). Code 104 (medium `-`) is not in the sheet.

Font sheets are at 1 image pixel = 1 game pixel, with a transparent background, 16 cells per row. The dark blue zone to the right of a glyph sets its width: draw it from the first column after the letter. When you import a glyph PNG (FONTS tab), the width is decided in this order: the first dark blue column of the PNG; otherwise the real width of the PNG in pixels (when narrower than a cell); otherwise the right edge of the drawing + 2. Do not change the size of a sheet.

## Images

Every image goes through the same checks:

1. **Size**: the PNG must have exactly the expected size (1 image pixel = 1 game pixel). A zoomed or resized image is refused with a message.
2. **Colors**: each pixel takes the nearest color of the original palette. The log says how many pixels were changed.
3. **Room**: if the image does not fit in its original room, the tool simplifies it automatically and puts the simplified version in the ROM. Your PNG is never modified and no extra file is created.

Delete a PNG to keep the original image. The transparent background is the color of index 0 in the palette.

Some notes per family:

- **title\\**: fixed height of 24 pixels, width a multiple of 8. The game centers the images. `title_15_START_MENU.png` separates the START of the menu from "PRESS START BUTTON"; deleting it restores the original.
- **intro\\**: fixed dimensions. The credits present in the 4 banks come from a single PNG. Colors are approximate.
- **legend\\**: the story of Bilano, which is in images, not text. 256 pixels wide, the height of the original. The images of a block must stay in order. Display times are in `legend_timing.json` (must be valid JSON, see the log if it is not).
- **fight\\**: the fight inscriptions (FIGHT, READY, GO!, K.O., W.K.O., CAPTURED) and CAPTURE CHANCE. `fight_02_RESULTS_SCREEN.png` is the results screen as drawn on screen: BONUS, the words, TOTAL and the digits. Deleting it restores the original layout.
- **gameover\\**: 672 x 232 pixels, "Garian has been vanquished." and GAME OVER in one image.
- **minigame\\**: 256 x 128 pixels, 256 colors. Black is a real color here, not a transparency.
- **names\\**: 80 x 16 pixels, 4 colors. Each name is replaced everywhere it appears (the log lists the places). There is no room limit.
- **notebook\\**: the notebook opened with X. `notebook_01` to `05`: page titles with their icon (JACK, ITEM, EQUIPMENT, STATUS, OPTION), 96 x 24. `notebook_06_DATA.png` (title of the right page, 32 x 16). `notebook_07` to `10`: the tabs, 32 x 32: left half = tab on the left side of the notebook, right half = tab on the right side. `notebook_11_JACK_MENU.png`: HP, HINT, LEVEL UP, OPTION and their "pts" boxes (80 x 96; the numbers are written by the game). `notebook_12` to `22`: OPTION page panels, 96 x 16 (MESSAGE, SOUND, WINDOW and one image per selected choice: FAST / MID / SLOW, MONO / STEREO, the 3 WINDOW levels). Bright green = background that the game recolors (normal or selected): keep it where it is. Each image must fit in its original room (otherwise it is adapted, see PNG_OPTIMIZATION). HP, B-HP, POINT and PTS of the bottom bar are not images (the game draws them pixel by pixel): not editable.

## Interface

Start with `DS Trad.bat`. Three tabs:

- **TEXTS**: choose a JSON file in the list. Each entry shows the `original` (protected), the `traduction` and the `note` (editable). Search with Ctrl+F. SAVE (Ctrl+S) writes the file; Auto Save does it every 5 seconds. If the file was changed by another program, SAVE asks before overwriting.
- **FONTS**: click a cell of a font sheet to give its slot a letter, import or export a glyph as PNG, or copy the original glyph of the game into the cell. The End Credits sheet is shown at half zoom and scrolls (mouse wheel).
- **MISC**: EXTRACT FROM... (choose the dumps), the xdelta patch location, and "Open dstrad folder".

The interface remembers the last file, the window size and the dump paths in `ds_trad_session.json`.

### xdelta patch (optional)

If a location is set in MISC, GENERATE also creates an `.xdelta` patch from the original track 1 used as the base (USA or Europe) to your translated track 1, and checks it. The patch works **only on that track 1**: a patch made from `Dark Savior (USA) (Track 1).bin` does not work on the European one, and the other way round.

## Command line

    python python\dstrad.py extract
    python python\dstrad.py generate
    python python\dstrad.py check

`check` does everything except writing the ROM. Run the commands from the tool folder.

Detailed commands (explicit paths, no session file):

    python python\dstrad.py export <track1.bin> <project_folder>
    python python\dstrad.py import <track1.bin> <project_folder> <translated_track1.bin> [--jp <JP_track1.bin>] [--jp-audio <JP_track2.bin>]

`--jp` restores the cigarette pack (inventory icon and Japanese maps) from the Japanese track 1; `--jp-audio` (needs `--jp`) points the music to the Japanese audio track. `import` is the old detailed command: GENERATE builds the full uncensored reference.

## Code (`python\`)

    dstrad.py      command line
    socle.py       disc image, game compression, characters
    projet.py      log, JSON reading with clear errors
    textes.py      text sources (dialogues, misc, main menu, Sound Test, mini-game, end credits)
    polices.py     font engine and the 5 fonts
    charset.py     the 15 reassignable slots
    fontgui.py     FONTS tab
    images.py      image families
    memoire.py     ROM in memory, positions on the European disc, placement of what overflows
    reference.py   reference disc built in memory
    commandes.py   EXTRACT and GENERATE sequences
    apercu.py      dialogue preview
    gui.py         interface
    xdelta.py      xdelta patch

Technical notes (extraction and generation, PNG processing, fonts, interface, version history) are in the `docs\` folder of the source repository; they are not part of the zip.
