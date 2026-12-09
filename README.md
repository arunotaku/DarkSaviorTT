# DS Trad 1.1.10: Dark Savior translation tool

DS Trad translates **Dark Savior** (Sega Saturn, USA or Europe disc): dialogues, menus, names, Sound Test, hidden mini-game, end credits, and the texts drawn as images (title screen, intro, legend, fights, Game Over, notebook...). It writes a translated disc image, and can also make an xdelta patch.

No game data is included: you need your own dumps of the game.

## Install

1. Python 3.8 or newer, with tkinter (included in the Windows installer).
2. `pip install pillow`
3. Start `DS Trad.bat` (or `DS_Trad.pyw`, without console).

## Dumps

Choose your BIN tracks in **MISC > EXTRACT FROM...**, or put them in the tool folder with these names:

| Tracks | Result |
|---|---|
| `Dark Savior (USA) (Track 1).bin` + `Dark Savior (Japan) (Track 1).bin` + `Dark Savior (Japan) (Track 2).bin` | USA, **uncensored** (recommended) |
| `Dark Savior (USA) (Track 1).bin` (+ `Dark Savior (USA) (Track 2).bin`) | USA, original |
| `Dark Savior (Europe) (Track 1).bin` + `Dark Savior (Japan) (Track 1).bin` + `Dark Savior (Japan) (Track 2).bin` | Europe (PAL), **uncensored** |
| `Dark Savior (Europe) (Track 1).bin` (+ `Dark Savior (Europe) (Track 2).bin`) | Europe (PAL), original |

The uncensored version restores the elements censored from the Japanese version, and the Japanese voices.

## How to translate

1. **EXTRACT FROM...**: creates your translation project in `ASSETS\`. Run it again whenever you want (after an update of the tool, or to change the dumps): your translations are kept.
2. **Translate** in `ASSETS\`: the `traduction` field of the JSON files, and the PNG images. Use the interface or any editor.
3. **GENERATE**: writes the translated game in `out\` (`Dark Savior Translated.cue` and its tracks), ready for an emulator or an SD card.

Read the end of the log: `[OK]`, `[WARNING]` (the game is written, but check this line) or `[ERROR]` (nothing is written). If writing fails, close the game in the emulator and try again.

## The interface

- **TEXTS**: pick a file, type the translation under each original line. Ctrl+F searches, Ctrl+S saves (or tick Auto Save). The preview shows the dialogue box as in the game.
- **FONTS**: the font sheets; give a slot a letter, import or export a glyph.
- **MISC**: EXTRACT FROM..., xdelta patch location, open the tool folder.

## ASSETS\ contents

    script\            dialogues (PROGRAM.507 / 508 / 509 / 517) and end credits (PROGRAM.505)
    misc.json          names, items, equipment, places, options, Yes / No
    main_menu.json     save screen
    sound_test.json    Sound Test
    mini_game.json     hidden mini-game
    charset.json       accented letters (see "Accented letters")
    fonts_*.png        the 5 fonts
    title\ intro\ legend\ fight\ gameover\ minigame\ names\ notebook\    images

## Texts

| Write | Meaning |
|---|---|
| `\n` | line break |
| `{02}{07}` | wait for a button, then new page (Ctrl+Enter or Shift+Enter types it) |
| `{NOM:xx}` | name no. xx of `misc.json` (`{NOM:02}` = Garian) |
| `{13}{xx}` | short pause in the typing |
| any other `{XX}` | game code: copy it as it is |

- A dialogue page has 4 lines. The preview shows a 5th line in red.
- A text longer than the original is moved elsewhere automatically; the log says so.
- Item descriptions in `misc.json` have a narrow column (about 11 characters). Keep `{0F}` in item names.
- `main_menu.json`: keep `{I}` to `{V}`. `sound_test.json`: do not translate "0" to "9". `mini_game.json`: no accents in this font (removed automatically); keep `%3d/%3d`.
- **End credits** (`script\PROGRAM.505.json`): one entry per line, no `\n`. `{LARGE}`, `{SMALL}`, `{MEDIUM}` choose the alphabet; keep `{03}`...`{04}` and `{05}`...`{06}`. No accents (replaced by the base letter). A line too wide stays in English with a `[WARNING]`.
- The JSON field names and `{NOM:xx}` are part of the format: do not translate them.

## Accented letters

The game has no accents: a letter takes the place of a symbol the game never shows. There are 15 such slots, French by default (é è ê ë à ç ô ù î û â). Any slot can take another letter, for example for Spanish.

To add a letter: set it in the FONTS tab (or in `ASSETS\charset.json`), run EXTRACT FROM..., draw it in the font sheet (or Import PNG in the FONTS tab), then GENERATE.

Font sheets are at 1 image pixel = 1 game pixel. The dark blue zone to the right of a glyph sets its width. Do not resize a sheet.

## Images

- Keep the exact size of the exported PNG (1 image pixel = 1 game pixel). A resized image is refused.
- Colors are snapped to the game palette. If an image is too heavy for the game, it is simplified automatically in the game (your PNG is not changed).
- Delete a PNG to keep the original image.
- `names\`: each name is replaced everywhere it appears. `minigame\`: black is a real color, not transparency. `notebook\`: keep the bright green background where it is.

## xdelta patch

Set a location in MISC: GENERATE then also writes an `.xdelta` patch. It applies **only to the track 1 it was made from** (USA or Europe), and does not include track 2.

## Command line

    python python\dstrad.py extract
    python python\dstrad.py generate
    python python\dstrad.py check

`check` does everything except writing the game. Run the commands from the tool folder.
