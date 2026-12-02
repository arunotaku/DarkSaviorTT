# PNG processing and automatic optimization

Code: `python/images.py` (`ecrire_png`, `_ouvrir`, `lire_png`, class `Reduction`, functions `reduire` and `effacer_reduit`); fonts: `python/polices.py`. Log: the colors snapped to the palette are reported with one line per image family (`resumer_ecarts`).

## One treatment for every re-imported PNG
Every image family (title, intro, legend, fight, Game Over, mini-game, fight names, CAPTURE CHANCE, notebook) reads its PNGs through the same two functions:
1. `_ouvrir`: reads any PNG mode (RGB, indexed, grayscale, alpha) as RGB; pixels with an alpha below 128 become the internal transparency color (0, 0, 80), the others keep their color without blending (an old opaque (0, 0, 80) background still counts as transparent). **Pixel ratio check**: 1 image pixel = 1 game pixel. The size must be exactly the expected one (fixed dimensions, width a multiple of 8); a zoomed image (x2, x3...) or an image with a different aspect ratio is refused with an explicit message.
2. `lire_png`: **palette snapping**: each pixel takes the nearest color of the original palette (the only colors the game can show). The log gives, per image, how many pixels in how many colors were outside the palette and snapped.
Then, if the image does not fit in the room of the original, the automatic reduction below applies (same algorithm for all families).
Fonts are sheets at 1 image pixel = 1 game pixel too (16 cells per row, 1 transparent pixel between cells, see `FONTS.md`); each pixel is read with the palette of the font (`couleurs.lire`, alpha < 128 = background) and a sheet of any other size is refused.

## Project rule: every re-exported PNG gets this treatment
Any PNG that EXTRACT exports and GENERATE re-imports, including a family added later, must:
- be read with `lire_png` (1:1 pixel check, palette snapping);
- fit in the room of its original image; when it does not, go through `reduire`: the reduced pixels go directly in the ROM, no `_REDUIT.png`, no `[WARNING]`, never a plain error;
- call `effacer_reduit` when it fits (deletes old `_REDUIT.png` files);
- be added to the list of families above and documented here (this file, in `docs\`), never in a file of `DSTrad.zip` other than README.md.
Images whose room is shared (title block, fight, notebook) are reduced together. Notebook: the images live in 3 LZSS blocks of PROGRAM.004 rewritten in place (629 tiles: titles, tabs, DATA; JACK page list; a copy of the JACK title), each within its original size; the OPTION panels share the room of fight table entries 59 to 69. Legend: the room of a legend image is the room of its file: the images are laid out again one after the other and PROGRAM.514 / 515 may grow up to its reserved sectors (514: 28,672 bytes for 27,574 originally; 515: 20,480 for 18,830). If the file no longer fits in its sectors it is moved to the free end of the data track (`Disque.remplacer_fichier`, 165 free sectors, directory entry updated; not tested in game). The import accepts the 12 shades of the Japanese version (`INDICES_LEGENDE`). Only if the file still overflows the 94,208-byte bank are the modified images adapted (reduction above). Our compressor is as good as the game's (27,210 bytes against 27,299 for the original 514 images).

## Rules for the PNGs
- **Export**: `ecrire_png` writes RGBA at 1 pixel = 1 game pixel; index 0 of the palette (background) is really transparent (alpha 0), never dark blue. Exception: the mini-game title (`transparent=False`, index 0 is a real black used by the picture; its transparency, if any, is read as that black).
- **Import**: only the colors of the original palette can be used (`lire_png`, `permis` limits the indices: legend = 0, 12, 14). Black is a real color.
- Legend: palette read in the VDP2 color RAM of the LONG AGO dump (`PALETTE_LEGENDE`); the 27 originals only use indices 0 (transparent), 12 (white 240) and 14 (near black 0, 0, 16). The intro / title family still uses `PALETTE_INTRO` (approximate colors, not checked against a dump).
- Fixed dimensions depending on the image (width a multiple of 8); clear error otherwise.

## Why a reduction
Each image must fit in the room of the original (intro, title, fight, Game Over, mini-game; legend: the room of its file). A smoothed drawing blends its colors with the background: each shade becomes a palette color and these scattered pixels compress badly (LZSS).

## Algorithm (if the image does not fit)
1. **Background separation**: each shade is split into "palette color + share of background". Under `SEUIL_FOND = 0.4` of color, the pixel becomes transparent; otherwise it takes the color alone.
2. **Color removal**: the least useful colors are removed one by one (cost = number of pixels x difference with the nearest color x contrast with the background: the white of the letters is kept the longest).
3. **Binary search**: the version with the most colors that fits is kept.
4. The result goes directly in the ROM; the PNG is not modified and no file is written (info line `adapted to the room of the original`). If even the simplest version does not fit: error.
5. Old `_REDUIT.png` files are deleted (`effacer_reduit`).
For groups of images with the same palette (intro, present in several banks) the reduction is shared.

## To do
Check the adapted images in game. To keep more colors, simplify the drawing at the source.
