# Font handling

Code: `python/polices.py` (engine and `POLICES` catalog), `python/socle.py` (`CHARS`, `ACCENT_CODES`), `python/textes.py` (text <-> codes conversion).

## The fonts (ASSETS\)
| PNG | Use | Cells |
|---|---|---|
| `fonts_script.png` | dialogues (PROGRAM.004) | 8x15, 1 bit/pixel |
| `fonts_menus.png` | `{0D}` messages (small font) | 8x12 |
| `fonts_saves.png` | main menu / saves (PROGRAM.506) | 12x16, palette |
| `fonts_soundtest.png` | Sound Test (PROGRAM.439) | 16x16, gray, LZSS |
| `fonts_credits.png` | end credits (PROGRAM.505) | 24x24, 4 bits/pixel by columns, palette |

## End credits font (`fonts_credits.png`)
PROGRAM.505, glyphs at 0xB710 (code `c` = glyph `c - 7`, 0x120 bytes, column by column), widths at 0x1D4C9 + code (on-screen advance = width - 2). Codes 07-103 in the sheet (253 cells): large alphabet 07-4E (digits, A-Z, a-z, `( ) / : © 「 」 , . -`), kana 4F-66, letters T R U E M O I S of the song title 67-6E, small italic 6F-BD (same order, then kana and Ⅱ in B7-BD), medium BE-104 (digits, A-Z, a-z, `( ) / : © ' , . -`). Code 104 overlaps the width table: not in the sheet. No unused cell, so no accent slot: accents are replaced by the base letter in `script\PROGRAM.505.json`. Colors: approximate palette (`PALETTE_GENERIQUE`), 9 top (dark green) to 1 bottom (pale green), 10-13 smoothing, 14 outline. Not in `charset.json`.

## PNG format
Sheet of 16 cells per row at **1 image pixel = 1 game pixel** (cell = glyph size, one transparent pixel between cells; sheet size = 16 x (width + 1) by rows x (height + 1)). The background is **really transparent**; the **opaque dark blue zone to the right** of the glyph sets its **width** (advance). On a single-glyph PNG import (`charset.remplacer_case` / `_largeur_png`) the width is decided in this order: first dark blue column (minus the font margin); else the real pixel width of the PNG if narrower than a cell; else right edge of the drawing + 2. The cell of code `c` is cell number `c - first code` (row = number / 16, column = number % 16).
The FONTS tab shows the sheet zoomed (zoom 4; Sound Test 3, End Credits 2 with a scroll bar) with the slots and, for the Main Menu font, the color legend; there is no guide image any more (the `fonts_xxx_guide.png` of 1.1.3 are neither written nor read). A sheet from before 1.1.3 (zoomed squares) is converted by EXTRACT (`polices.convertir_ancien`) and kept as `fonts_xxx_old_zoom.png`; GENERATE refuses it until then.
The accent cells are pre-filled with the base letter: to be redrawn.

## Letters = 15 reassignable slots (`charset.json`)
The game has no accents: a letter takes the place of a symbol the game never displays. Original game: 15 slots, `2E $`, `30 &`, `3C <`, `3E >` (not in the Sound Test: ">>"), `40 @`, `5B-60`, `7B-7E`. Default: French (`5B-60` é è ê ë à ç all fonts; `7B-7E` ô ù î û script + `{0D}`; `40` â script only). `ASSETS\charset.json` gives each slot a letter, a base letter (pre-fill) and its fonts; the main menu refuses the letters it does not have, the mini-game removes accents. The FONTS tab edits it. Code: `python/charset.py` (rewrites `socle.CHARS`, `ACCENT_CODES`, `Police.accents`, `textes.ACCENTS_ST` at start-up).

## Adding a letter
1. FONTS tab (or edit `charset.json`): letter, base, fonts of the slot.
2. EXTRACT: the cell is pre-filled with the base letter, without touching the cells already drawn (`completer_png`).
3. Draw it (sheet in an image editor, or FONTS tab: Import PNG), then GENERATE.

## Adding a font
An entry `Police(...)` in `POLICES`: storage (Direct / Compresse), coding (Lignes1bpp, Colonnes4bpp, Lignes4bpp), widths (bytes or 32-bit words), colors (Binaire, Palette, Gris).

## Preview
`apercu.py` and the GUI read these PNGs back (`Fonte`): advance = width + 2, space = 7 (dialogues).
