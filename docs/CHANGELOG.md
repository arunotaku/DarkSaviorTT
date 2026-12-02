# DS Trad history

## 1.1.9
- **Notebook** (menu opened with X): EXTRACT creates `ASSETS\notebook\` (22 PNG): page titles with their icon (JACK, ITEM, EQUIPMENT, STATUS, OPTION), DATA, the 4 tabs (left and right versions), the JACK page list (HP, HINT, LEVEL UP, OPTION) and the OPTION page panels (MESSAGE, SOUND, WINDOW and their choices). GENERATE writes them back (PROGRAM.004: LZSS blocks rewritten in place, OPTION panels in the fight table; automatic reduction if an image is too heavy). HP, B-HP, POINT and PTS of the bottom bar are drawn pixel by pixel by the game: not exported.

## 1.1.8
- **GALLON health bar portrait**: the uncensored reference takes the Japanese palette of the small portrait (palette byte +0xB of the character table of PROGRAM.004, k 68 and 69: 2 in US, 1 in JP; taken from the Japanese track 1). The fight sprite is unchanged.
- Documentation: `EXTRACTION.md` translated to English; the `docs\` technical notes are now published in the repository (not in the zip).

## 1.1.7
- FONTS tab, Import PNG: the width now follows the PNG. The dark blue marker column is read (before it was ignored and the width came from the right edge of the drawing + 2, so a glyph exported then re-imported got a different width); without blue, the real width of the PNG is used when it is narrower than a cell; a full-cell PNG without blue keeps the old rule. The panel text was reworded.

## 1.1.6
- TEXTS editor: **Ctrl+Enter** or **Shift+Enter** inserts `{02}{07}` (Enter alone still inserts `\n`). Nothing else changed.

## 1.1.5
- **End credits** (staff roll of every Parallel, PROGRAM.505, US version): EXTRACT creates `ASSETS\script\PROGRAM.505.json` (194 lines, one entry per line) and `ASSETS\fonts_credits.png` (24x24 font, 253 cells: large, small italic and medium alphabets, kana). GENERATE rewrites the lines in place (same number of lines, room of the English text: 10,842 bytes) and the glyphs and widths of the sheet. Syntax: `{LARGE}` `{SMALL}` `{MEDIUM}` (alphabet), `{+n}` / `{-n}` (spacing, kerning), `{03}`-`{06}` (game display codes), `{XX}` (other glyph). Accents are replaced by the base letter (no free cell in this font). A line wider than 352 pixels stays in English with a `[WARNING]`.
- TEXTS tab: credits preview (line centered with the colors of the sheet, width).
- FONTS tab: End Credits sheet at zoom 2 with a scroll bar (mouse wheel); a font without slot shows the letter and alphabet of the cell.

## 1.1.4
- **J.City restored from the Japanese dump**: maps PROGRAM.027, 050, 067, 069 and 107 added to the Japanese scenery (`CARTES_JP`, whole maps like the bar): neon signs (CABARET pub, COKE, dancer), posters, wall reliefs, in every room variant.

## 1.1.3
- **Letters editable without code**: `ASSETS\charset.json` (created by EXTRACT / GENERATE, French by default) assigns a letter to each of the 15 slots the game never displays (2E, 30, 3C, 3E, 40, 5B-60, 7B-7E); new `python/charset.py`. New **FONTS tab** (`python/fontgui.py`): click a cell, give a slot its letter (¿ ¡ ñ...), Import / Export PNG of a glyph (width always automatic), "Copy to Cell" for the base letter (always the original glyph of the game, read in the US dump: works after an import, and with `base` = the slot's own symbol). `base` is now looked up in the game's own table (a `!` base used the glyph of the digit 0). Font names in the list: Dialogs, Notebook, Main Menu, Sound Test. The window title no longer shows the open JSON. The default set gives the same ROM as before.
- **Real transparency in every PNG**: EXTRACT writes RGBA with a transparent background (index 0 of the palette); the dark blue (0, 0, 80) background of the first versions is gone. On import, a pixel more than half transparent is background, the others keep their color (no blending); an old opaque dark blue background is still accepted. The mini-game title keeps its black (color 0 is a real color there).
- **Fonts at 1 image pixel = 1 game pixel** like all the other PNG (no more enlarged squares): 16 cells per row, transparent background, opaque dark blue width marker. The old zoomed sheets are converted automatically by EXTRACT (kept as `fonts_xxx_old_zoom.png`). The zoomed `fonts_xxx_guide.png` was dropped the same day: the FONTS tab shows the codes, letters and colors.
- **Legend palette checked against the game** (VDP2 color RAM of the LONG AGO dump): the 27 images only use indices 0 (transparent), 12 (white) and 14 (near black). `PALETTE_LEGENDE` replaces the approximate intro palette for this family and the snapping is limited to these three indices.
- **Legend display times**: EXTRACT creates `ASSETS\legend\legend_timing.json` (duration in frames of each legend image, one block per fresco, US values). GENERATE writes the durations into PROGRAM.514 / 515 and gives a `[WARNING]` when the total of a block differs from the original game (the fresco may not be in step any more). The images of a block must stay in order.
- **Legend: 12 shades and relocation** (like the Japanese version, same format): the import accepts the 12 palette indices of the smooth text (0-5, 7, 11-15). A legend file that no longer fits in its disc sectors (US: 14 and 10 sectors) is moved to the free zeros at the end of the data track (165 sectors, directory entry updated), up to the 94,208-byte bank. Not tested in game yet.
- **Legend 514 too heavy**: only the heaviest images are simplified (white only), one by one, until the file fits; the others keep white, dark edge and transparency (before, all the modified images lost their dark edge).
- **Shorter logs**: the colors snapped to the palette are reported with one line per image family (names of the first three), long lists of images are shortened ("11 images (first ... last)"), and the memory table merges the identical rows of several banks (`PROGRAM.507 / 508 / 509 / 517 intro_02...`).

## 1.1.2
- **Legend of the frescoes**: new image family `ASSETS\legend\` (PROGRAM.514 / 515, 27 images: "Long ago, on the seventh moon of the Lavian calendar year 280..." up to the Diary of Wouda). Created by EXTRACT, re-imported by GENERATE. Images of a file share their room.
- `memoire.Rom.agrandir`: a file can now be rewritten with a different size when it fits in its sectors.
- **Legend**: the room of an image is the room of its file (it may grow up to its reserved sectors, info line, no warning); the modified images are adapted automatically only if the file still overflows. Rule written in `PNG_OPTIMIZATION.md` for every future re-exported PNG.
- **Automatic reduction without `_REDUIT.png` or `[WARNING]`**, for every PNG: the adapted version goes directly in the ROM (info line in the log), old `_REDUIT.png` files are deleted. The colors that stand out from the background (white of the letters) are kept the longest.
- **CAPTURE CHANCE about 20 times faster**: the PROGRAM.007 compressor searches its matches with `bytes.rfind`; same size (30,905 bytes with the current image), 0.3 s instead of about 7 s (GENERATE seemed blocked on this step).
- `DarkSaviorScript.ttf` (dialogue font for GIMP) moved to the root of dstrad and listed in README "Folder contents".
- `DSTrad.zip` contains only `README.md`, `DS_Trad.pyw`, `DS Trad.bat` and `python\*.py` (no `docs\`, ASSETS, BIN or `out\`).
- **One documentation folder**: the working notes (`CARTE_DU_DISQUE.md`, `ERREURS.md`) and `police_ttf.py` moved from `notes_dev\` to `docs\`; `notes_dev\` is removed. None of `docs\` goes in the zip.

## 1.1.1
- **Everything in English**: user interface, logs (`[OK]`, `[WARNING]`, `[ERROR]`), error messages, code comments and documentation.
- **ASSETS renamed**: `combat\` -> `fight\` (`combat_02_RESULTATS_ECRAN.png` -> `fight_02_RESULTS_SCREEN.png`), `noms_combat\` -> `names\` (`nom_XXX.png` -> `name_XXX.png`), `titre\` -> `title\`, `minijeu\` -> `minigame\` (`minijeu_titre.png` -> `minigame_title.png`), `intro_13_A_SUIVRE_PARALLEL_IV.png` -> `intro_13_TBC_IN_PARALLEL_IV.png`, `police_*.png` -> `fonts_*.png`. The unused `ASSETS\apercu\` folder (and the old `apercu\` output folder, `Apercu.bat` and the `apercu` command line) is removed.
- **No more `reference\` folder**: the reference disc is rebuilt in memory from the dumps (chosen in EXTRACT FROM..., remembered in the session) each time it is needed; `reference.json` content (known SHA-1 of the dumps, modes) moved into `python/reference.py`. The cue file is built in Python.
- `dstrad.py` moved to `python\dstrad.py`; `Extract.bat` / `Generate.bat` call `python python\dstrad.py ...`.
- The "Open output folder" button became **Open dstrad folder**.
- **Same processing for every re-imported PNG**: 1:1 pixel check (zoomed or stretched images are refused with a clear message), snapping to the original palette with a per-image report, same automatic reduction (see `PNG_OPTIMIZATION.md`).
- **Output folder `sortie\` renamed `out\`.**
- **File name prefixes in English**: `combat_*` -> `fight_*` (in `fight\`), `titre_*` -> `title_*` (in `title\`). Existing files must be renamed (the tool looks for the new names; EXTRACT recreates them).
- **US only with its audio track**: EXTRACT FROM... has a new **US Track 2** field. When it is filled (US only), the reference is the original US disc with its audio, GENERATE copies the US Track 2 into `out\` and the cue file has `TRACK 02 AUDIO` with the 13 music indexes. Left empty, the result is still a one-track cue.
- Docs renamed: `PNG_OPTIMIZATION.md`, `DS_TRAD_TOOL.md`, `FONTS.md`.

## 1.1
- **Collapsible previews**: "Preview Original" and "Preview Translation" have an arrow on the left (▼ expanded, ▶ minimized); you can reduce Original to look at Translation. State kept between sessions.
- **Auto Save**: saves every 5 seconds when the box is checked (regular timer, replaces the old delay after typing that did not trigger). Message in the status bar if the save is waiting (invalid JSON writing, file modified elsewhere).
- **xdelta**: messages of the MISC tab and of the log corrected: the patch only applies to `Dark Savior (USA) (Track 1).bin` and does not work on the PAL ROM.
- **EXTRACT FROM... window**: the EXTRACT / Cancel buttons stay at the bottom when switching several times between "US only" and "US + JP" (the JP rows came back after the buttons).
- Documentation: `docs\` (extraction, generation, PNG optimization, fonts, tool); `DSTrad.zip` archive without any game file.

## 1.0
First version: TEXTS and MISC tabs, preview, search, SAVE / GENERATE, EXTRACT FROM..., xdelta patch, output "Dark Savior Translated".
