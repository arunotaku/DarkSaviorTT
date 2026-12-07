# DS Trad: graphical interface

Start: `DS Trad.bat` (shows the errors) or `DS_Trad.pyw` (no console). Requirements: Python with tkinter + Pillow. The session is remembered in `ds_trad_session.json`.

## Files
- `DS_Trad.pyw` / `DS Trad.bat`: launchers at the root.
- `python/gui.py`: the whole interface. `Apercu` (rendering), `Editeur` (protected text area), `App` (window, tabs, tasks).
- `python/xdelta.py`: VCDIFF patch. `python/commandes.py`, `reference.py`: used as they are (parameter `ecrire` = function that receives the log).
- `python/dstrad.py`: command line (`extract`, `generate`, `check`, `export`, `import`).

## Editor
A single `Text`: only `traduction` and `note` can be edited. Each field is bounded by two marks (`t<k>s/e`, `n<k>s/e`); keys, paste, cut and delete are intercepted and refused outside a field. Text is shown as in the JSON (`\n`, `\"`); `proteger()` converts what is typed or pasted; `sauver()` validates each field with `json.loads` (error = nothing saved, cursor on the field).
SAVE: written through `.tmp`, confirmation if the file changed on disk. Auto Save: a timer (`cycle_autosave`, `AUTOSAVE_MS = 5000`) saves every 5 seconds when the box is checked and there are changes; paused (message in the status bar) if a field is invalid or if the file changed elsewhere.

## Preview
The titles "Preview Original" and "Preview Translation" are collapsible: click the title (▼ expanded, ▶ minimized). The state is kept in `ds_trad_session.json` (`apercu_o`, `apercu_t`).
`Apercu.dialogue` reuses `apercu.mettre_en_page` and `dessiner_page(zoom=2)` on a black background (cropped box). `Apercu.generique` for `script/PROGRAM.505.json` (end credits): the line centered on 352 pixels with the colors of `fonts_credits.png`, its width, and the accents replaced. `Apercu.simple` for the JSON files that are not dialogues (menu, Sound Test, mini-game, misc): indicative position and spacing. Names: misc.json (original for "original", translation otherwise; the version being edited if misc.json is open).

## Long tasks
`App.lancer(titre, fn)` runs `fn(ecrire)` in a thread; log lines go through a queue and are shown in a window. Extraction, GENERATE and xdelta use it. Log lines start with `[OK]`, `[WARNING]` or `[ERROR]`.

## FONTS tab
`python/fontgui.py` (`PageFonts`, shown by `App.afficher_onglet`): sheet of the chosen font on a canvas (fixed zoom 4), every slot outlined in yellow, panel on the right shown only when a cell is selected (letter, base + Copy to Cell, fonts, Import / Export PNG); color legend under the sheet for Main Menu; Sound Test sheet at zoom 3, End Credits at zoom 2 (others 4); a sheet taller than 560 pixels scrolls (scroll bar, mouse wheel; clicks use `canvasx` / `canvasy`); the End Credits font has no slot (`charset.FONTS` has no key for it), the cell title shows the letter and its alphabet; selected glyph at zoom 10; window minimum size 1310 x 753. Only draws the window: the logic is in `charset.py` (`assigner`, `remplacer_case`, `copier_case`, `exporter_case`, `case_de`). Not run under Windows by the author.

## MISC tab
EXTRACT FROM... (chooses the dumps, remembered in the session and reused by GENERATE; the "USA / PAL Track 1" row takes the USA or the European track 1, the session keys stay `us1` / `us2`), xdelta location, "Open dstrad folder" (opens the folder of the tool; `out\` is inside it). The "Dumps:" line names the base disc read from the header of the track 1 (`reference.famille_fichier`).

## Customizing
- Colors: constants at the top of `gui.py` (BG, PANEL, FG, ACCENT...).
- Offered JSON files: `JSON_FIXES` and `lister_json`.
- Preview zoom / crop: `ZOOM_APERCU`, `CROP`.
- Default patch name: `NOM_XDELTA`; output names: `OUT_NAME` in `reference.py`.
- Preview fonts of the non-dialogue JSON files: `i_police` in `App.maj_apercu`.

## EXTRACT FROM... window
The button frame is placed at the bottom (`side='bottom'`): showing / hiding the JP rows no longer changes the order of the elements.

## Known limits
The xdelta only applies to the track 1 it was made from (USA or Europe).
