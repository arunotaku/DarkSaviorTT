"""8x8 tile images: one common engine, several families of images described at the bottom of the file.

  TITLE SCREEN (folder title\\, 0BOOT.BIN)
    0BOOT descriptor table (20 bytes: colors, compressed size, palette, tiles, maps).
    Each block = 8 bits/pixel tiles compressed with LZSS + one map (w x 3 tiles) per text; the game
    centers each text according to its width, which can therefore change (multiples of 8 pixels).
    Adding an image of this type = adding a BlocTitre entry in TITRE.

  INTRO (folder intro\\, banks PROGRAM.507 / 508 / 509 / 517)
    32-bit word at 0x2C of each bank: table of pointers to images
    [16-bit type][width][height in tiles][16-bit compressed size][LZSS], 4 bits/pixel tiles
    stored column by column. The credits are in the 4 banks: a single image of the
    project replaces them everywhere. Fixed dimensions; the recompressed image must fit in the room
    of the old one (the rest of the room is filled with zeros).
    Adding an image of this type = adding an entry in INTRO.

  FIGHT (folder fight\\, PROGRAM.004)
    Table of pointers at 0x17A54: [16-bit compressed size][LZSS], 4 bits/pixel tiles row by
    row. WINNER and the results screen sheet. Fixed dimensions; room shared by the images.
    Adding an image of this type = adding an entry in COMBAT.
    The results sheet can also be drawn "as on screen" (fight_02_RESULTS_SCREEN.png):
    the tool cuts it back into a sheet and modifies the code that places the pieces (BONUS before the word).

  GAME OVER (folder gameover\\, PROGRAM.496)
    A single image of 84 x 29 tiles, 8 bits/pixel ("Garian has been vanquished." + "GAME OVER"):
    palette of 124 colors, uncompressed map, LZSS tiles. Fixed dimensions; the recompressed tiles
    must fit in the original room (the RAM is occupied after the file).

  FIGHT NAMES (folder names\\, banks PROGRAM.507 / 508 / 509 / 517)
    Names under the portraits of the VS screen: 80 x 16 images, 2 bits/pixel, uncompressed, one list
    per bank. One PNG per different name, applied wherever it appears. Fixed size.

  LEGEND (folder legend\\, PROGRAM.514 / 515)
    Story of Bilano shown over the frescoes ("Long ago, on the seventh moon..."): 16 + 11 images,
    same format as the intro, table of pointers at +8 of the file. legend_514_01.png ... legend_515_11.png.

  NOTEBOOK (folder notebook\\, PROGRAM.004)
    Notebook opened with X: page titles with their icon (JACK, ITEM, EQUIPMENT, STATUS, OPTION), DATA,
    tabs, JACK page list (HP, HINT, LEVEL UP, OPTION) and OPTION page panels (MESSAGE, SOUND, WINDOW).
    4 bits/pixel tiles in LZSS blocks rewritten in place, OPTION panels in the fight table. Fixed size.

  MINI-GAME (folder minigame\\, PROGRAM.495)
    Title image of the hidden mini-game, 256 x 128 pixels, 8 bits/pixel not cut into tiles, LZSS.
    32-bit compressed size just before the palette (256 colors); the image must fit in its place.

Colors: use only those already present in the image. Index 0 of every palette is the transparency:
the PNGs are exported as RGBA with a really transparent background (and 1 image pixel = 1 game pixel).
"""
import hashlib
import json
import os
import struct

from . import memoire as M
from . import socle as S
from .projet import octets

TRANSP = (0, 0, 80)      # internal color of the transparency (never written in a PNG: the alpha channel is)
SEUIL_ALPHA = 128        # alpha below this: transparent pixel


# ============================================================================
# Moteur commun
# ============================================================================
def palette_rgb15(data, adr, n):
    out = []
    for i in range(n):
        c = struct.unpack('>H', data[adr + 2 * i:adr + 2 * i + 2])[0]
        out.append(((c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, ((c >> 10) & 31) * 255 // 31))
    out[0] = TRANSP
    return out


def palette_unique(pal):
    """Two identical entries: the 2nd one is shifted by one unit of blue (invisible), so that each
    index keeps its own color when the tool reads the PNG back."""
    pal = list(pal)
    for i in range(1, len(pal)):
        while pal[i] in pal[:i]:
            pal[i] = (pal[i][0], pal[i][1], pal[i][2] + (1 if pal[i][2] < 255 else -1))
    return pal


def tuile_vers_pixels(t, bpp):
    if bpp == 8:
        return [list(t[y * 8:y * 8 + 8]) for y in range(8)]
    return [[(t[y * 4 + x // 2] >> (4 * (1 - x % 2))) & 15 for x in range(8)] for y in range(8)]


def pixels_vers_tuile(px, r, c, bpp):
    if bpp == 8:
        return bytes(px[r * 8 + y][c * 8 + x] for y in range(8) for x in range(8))
    return bytes((px[r * 8 + y][c * 8 + x] << 4) | px[r * 8 + y][c * 8 + x + 1]
                 for y in range(8) for x in range(0, 8, 2))


def assembler(tuiles, w, h, bpp):
    """tuiles[r][c] (bytes) -> pixels [row][column]."""
    px = [[0] * (w * 8) for _ in range(h * 8)]
    for r in range(h):
        for c in range(w):
            tp = tuile_vers_pixels(tuiles[r][c], bpp)
            for y in range(8):
                px[r * 8 + y][c * 8:c * 8 + 8] = tp[y]
    return px


def ecrire_png(px, pal, path, transparent=True):
    """Palette indices -> RGBA PNG at 1 image pixel = 1 game pixel; index 0 (background) is really
    transparent (transparent=False: a full picture whose index 0 is a real color, like the mini-game title)."""
    from PIL import Image
    h, w = len(px), len(px[0])
    lut = [tuple(c) + (255,) for c in pal]
    if transparent:
        lut[0] = (0, 0, 0, 0)
    Image.frombytes('RGBA', (w, h), bytes(c for row in px for v in row for c in lut[v])).save(path, optimize=True)


class ErreurImage(Exception):
    pass


_JOURNAL = None          # log of the current import (set by importer): colors snapped to the palette
_SIGNALEES = set()       # images already reported during this import


def _erreur_dimensions(nom, W, H, attendu, texte):
    """Same message for every image family; detects a zoomed export or a different aspect ratio."""
    if attendu and W % attendu[0] == 0 and H % attendu[1] == 0 and W // attendu[0] == H // attendu[1] > 1:
        return ErreurImage(f'{nom}: {W}x{H} pixels, expected {attendu[0]}x{attendu[1]}. The image looks '
                           f'zoomed x{W // attendu[0]}: save it at 1 image pixel = 1 game pixel.')
    if attendu and W * attendu[1] != H * attendu[0]:
        return ErreurImage(f'{nom}: {W}x{H} pixels, expected {attendu[0]}x{attendu[1]}. The aspect ratio '
                           f'is different: the image must not be stretched or cropped.')
    return ErreurImage(texte)


def _ouvrir(path, hauteur=None, taille=None, fond=None):
    """PNG -> (width, height, RGB bytes), the same way for every image family. Transparent pixels (alpha
    below SEUIL_ALPHA) become the transparency color, the others keep their color without blending;
    indexed, grayscale and RGBA PNGs are all converted to RGB (fond: color of the transparency, for a picture
    whose index 0 is a real color). An opaque (0, 0, 80) background (old
    exports) still counts as transparent.
    hauteur: required height in pixels; taille: required (width, height). The width must be a multiple
    of 8, and 1 image pixel is 1 game pixel (zoomed or stretched images are refused)."""
    from PIL import Image
    nom = os.path.basename(path)
    try:
        im = Image.open(path)
        im.load()
    except OSError as ex:
        raise ErreurImage(f'{nom}: unreadable image ({ex})')
    if im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info:
        im = im.convert('RGBA')
        rgb = im.convert('RGB')
        rgb.paste(fond or TRANSP, mask=im.getchannel('A').point(lambda a: 255 if a < SEUIL_ALPHA else 0))
        im = rgb
    im = im.convert('RGB')
    W, H = im.size
    if taille and (W, H) != taille:
        raise _erreur_dimensions(nom, W, H, taille, f'{nom}: {W}x{H} pixels instead of {taille[0]}x{taille[1]} '
                                                    f'(fixed dimensions)')
    if W % 8 or (hauteur and H != hauteur):
        raise _erreur_dimensions(nom, W, H, None, f'{nom}: {W}x{H} pixels; the height must be {hauteur} '
                                                  f'and the width a multiple of 8')
    return W, H, im.tobytes()


_ECARTS = []             # images of the current family with colors outside the palette (name, pixels)


def lire_png(path, pal, hauteur=None, taille=None, permis=None, fond=None):
    """PNG -> palette indices (nearest color). Same processing for every image: dimensions checked at
    1:1, then each pixel takes the nearest color of the palette (the only colors the game can show);
    permis: the indices the picture may use (default: all). The colors that had to be snapped are
    reported in the log, one line per family (see resumer_ecarts)."""
    W, H, b = _ouvrir(path, hauteur, taille, fond)
    cache = {}
    candidats = list(permis) if permis else range(len(pal))

    def proche(c):
        if c not in cache:
            cache[c] = min(candidats, key=lambda i: sum(abs(a - b) for a, b in zip(pal[i], c)))
        return cache[c]
    px = [[proche(tuple(b[3 * (y * W + x):3 * (y * W + x) + 3])) for x in range(W)] for y in range(H)]
    if _JOURNAL is not None and path not in _SIGNALEES:
        _SIGNALEES.add(path)
        exact = {pal[i] for i in candidats}
        hors = sum(1 for k in range(0, len(b), 3) if tuple(b[k:k + 3]) not in exact)
        if hors:
            _ECARTS.append((os.path.basename(path), hors))
    return px


def resumer_ecarts(j):
    """One log line for the images of a family whose colors were snapped to the palette."""
    if _ECARTS:
        n = len(_ECARTS)
        noms = ', '.join(f'{nom} ({octets(px)} px)' for nom, px in _ECARTS[:3]) + (', ...' if n > 3 else '')
        j.info(f'{n} image(s) had pixels outside the palette, snapped to the nearest color: {noms}')
        _ECARTS.clear()


def noms_courts(noms):
    """'a.png, b.png' for 3 names or fewer, 'N images (first ... last)' beyond."""
    noms = list(noms)
    return ', '.join(noms) if len(noms) <= 3 else f'{len(noms)} images ({noms[0]} ... {noms[-1]})'


# ============================================================================
# Automatic reduction (image too heavy)
# ============================================================================
# A smoothed drawing blends its colors with the dark blue background: each shade becomes a palette
# color and these scattered pixels compress badly. The reduction:
#   1. splits each shade into "palette color + share of background": a pixel with less than
#      SEUIL_FOND of color becomes transparent, the others take the color alone;
#   2. removes the least useful colors one by one (few pixels, close to another one),
#      and keeps the version with the most colors that fits in the room.
# The result is used for the ROM and saved next to the PNG (suffix _REDUIT) for checking.
SEUIL_FOND = 0.4
SUFFIXE_REDUIT = '_REDUIT.png'


def _ecart(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


class Reduction:
    """Reduction shared by one or more images. pal: one palette, or a list of palettes (one per
    image); images with the same palette form a group and share their colors."""

    def __init__(self, pal, images, permises=None):
        pals = pal if pal and isinstance(pal[0], list) else [pal] * len(images)
        perms = permises if isinstance(permises, list) else [permises] * len(images)
        self.pals, self.groupe, permis = [], [], {}
        for p, pm in zip(pals, perms):
            if p not in self.pals:
                self.pals.append(p)
            g = self.pals.index(p)
            self.groupe.append(g)
            permis.setdefault(g, set()).update(pm if pm is not None else range(len(p)))
        self.permises = {g: sorted(v - {0}) for g, v in permis.items()}     # colors of the original
        compte, decomp, self.indices = {}, {}, []      # indices: decomposed color of each pixel
        for (W, H, b), g in zip(images, self.groupe):
            ind = []
            for k in range(0, len(b), 3):
                c = b[k:k + 3]
                if (g, c) not in decomp:
                    decomp[g, c] = self._decomposer(tuple(c), g)
                i = decomp[g, c]
                compte[g, i] = compte.get((g, i), 0) + 1
                ind.append(i)
            self.indices.append((W, H, ind))
        # removal order: at each step, the color whose merge with its nearest neighbor
        # costs the least (number of pixels x color difference x contrast with the background):
        # the colors that stand out from the background (white of the letters) are kept the longest
        restantes = sorted(k for k in compte if k[1])

        def ecart(a, b):
            return _ecart(self.pals[a[0]][a[1]], self.pals[b[0]][b[1]])
        self.etapes = [list(restantes)]
        while len(restantes) > 1:
            def cout(i):
                return compte[i] * ecart(i, (i[0], 0)) * min(
                    (ecart(i, k) for k in restantes if k != i and k[0] == i[0]), default=ecart(i, (i[0], 0)))
            restantes = [k for k in restantes if k != min(restantes, key=cout)]
            self.etapes.append(list(restantes))

    def _decomposer(self, c, g):
        """Palette color (without the background) that, blended with the background, best approximates c."""
        pal = self.pals[g]
        T, mieux = pal[0], None
        for i in self.permises[g]:
            d = [p - t for p, t in zip(pal[i], T)]
            n = sum(v * v for v in d)
            a = max(0.0, min(1.0, sum((x - t) * v for x, t, v in zip(c, T, d)) / n)) if n else 1.0
            e = _ecart(c, [t + a * v for t, v in zip(T, d)])
            if mieux is None or e < mieux[0]:
                mieux = (e, i, a)
        if mieux is None:
            return 0
        e, i, a = mieux
        if _ecart(c, T) <= e or a < SEUIL_FOND:
            return 0
        return i

    def pixels(self, etape):
        garde, res = self.etapes[etape], []
        for (W, H, ind), g in zip(self.indices, self.groupe):
            pal = self.pals[g]
            mem = [k[1] for k in garde if k[0] == g]
            corr = [(min(mem, key=lambda k: _ecart(pal[i], pal[k])) if i and mem else 0) for i in range(len(pal))]
            res.append([[corr[i] for i in ind[y * W:(y + 1) * W]] for y in range(H)])
        return res

    def chercher(self, tient):
        """Smallest step (most colors) whose images fit: (pixels, number of colors)
        or None. tient(list of pixels) -> bool. Binary search."""
        lo, hi = 0, len(self.etapes) - 1
        if not tient(self.pixels(hi)):
            return None
        while lo < hi:
            m = (lo + hi) // 2
            if tient(self.pixels(m)):
                hi = m
            else:
                lo = m + 1
        return self.pixels(lo), len(self.etapes[lo])


def reduire(chemins, pal, tient, j, originaux, hauteur=None, taille=None, fond=None):
    """Adapts PNGs that are too heavy to their room. Returns the reduced pixels (they go in the ROM in
    place of the PNG, which is not modified; no file is written), or None if even the simplest version does not fit. originaux: original pixels, whose
    colors are the only ones used."""
    permises = [{v for row in px for v in row} for px in originaux]
    r = Reduction(pal, [_ouvrir(p, hauteur, taille, fond) for p in chemins], permises)
    res = r.chercher(tient)
    if res is None:
        return None
    pxs, n = res
    for p in chemins:
        effacer_reduit(p)                  # no _REDUIT.png any more (old ones are deleted)
    noms = noms_courts(os.path.basename(p) for p in chemins)
    j.info(f'{noms}: adapted to the room of the original ({n} color(s) kept)')
    return pxs


def effacer_reduit(chemin):
    """Deletes an old _REDUIT.png that is no longer needed (the image fits without reduction)."""
    try:
        os.remove(chemin[:-4] + SUFFIXE_REDUIT)
    except OSError:
        pass


# ============================================================================
# Title screen (0BOOT.BIN)
# ============================================================================
class BlocTitre:
    """An entry of the 0BOOT descriptor table (RAM address of the "compressed size" field).
    contraintes: [(image indices, maximum total width in tiles, label)]."""

    def __init__(self, numero, descripteur, palette, noms, contraintes=(), variante=None):
        self.numero, self.descripteur, self.palette = numero, descripteur, palette
        self.noms, self.contraintes, self.variante = noms, contraintes, variante


class VarianteMenu:
    """Recycled entry (unused in the US version) that becomes a distinct image when its PNG exists:
    the code is modified to draw it instead of the "remplace" entry."""

    def __init__(self, index, remplace, patch_code):
        self.index, self.remplace, self.patch_code = index, remplace, patch_code


FICHIER_TITRE = '0BOOT.BIN'
BASE_TITRE = 0x06010000
HAUTEUR_TITRE = 3                    # tiles


def _code_titre(ram):
    """Position in 0BOOT.BIN of a RAM address (US disc) of its code."""
    return M.ici(FICHIER_TITRE, ram - BASE_TITRE)


class EcranTitre:
    dossier = 'title'
    titre = 'Title screen'

    def __init__(self, blocs):
        self.blocs = blocs

    @staticmethod
    def _u32(d, o):
        return struct.unpack('>I', d[o:o + 4])[0]

    def lire_bloc(self, d, bloc):
        desc = M.ici(FICHIER_TITRE, bloc.descripteur - BASE_TITRE)
        size, src, maps = self._u32(d, desc), self._u32(d, desc + 8) - BASE_TITRE, self._u32(d, desc + 12) - BASE_TITRE
        tiles = S.lzss_decompress(d[src:src + size])
        objs = []
        for i in range(len(bloc.noms)):
            w, h, ptr = struct.unpack('>HHI', d[maps + 8 * i:maps + 8 * i + 8])
            ent = struct.unpack('>%dH' % (w * h), d[ptr - BASE_TITRE:ptr - BASE_TITRE + 2 * w * h])
            objs.append((w, h, ptr - BASE_TITRE, ent))
        return tiles, objs, src, size, desc, maps

    @staticmethod
    def coder(images):
        """Images (pixels) -> (distinct tiles, maps [(width, height, entries)])."""
        tset, index, cartes = [], {}, []
        for px in images:
            h, w = len(px) // 8, len(px[0]) // 8
            ent = []
            for r in range(h):
                for c in range(w):
                    t = pixels_vers_tuile(px, r, c, 8)
                    if t not in index:
                        index[t] = len(tset); tset.append(t)
                    ent.append(index[t] * 2)
            cartes.append((w, h, ent))
        return tset, cartes

    @staticmethod
    def rendre(tiles, w, h, ent):
        return assembler([[tiles[(ent[r * w + c] // 2) * 64:(ent[r * w + c] // 2) * 64 + 64] for c in range(w)]
                          for r in range(h)], w, h, 8)

    def variante_active(self, d, bloc):
        v = bloc.variante
        return v is not None and all(struct.unpack('>H', d[_code_titre(o):_code_titre(o) + 2])[0] == new
                                     for o, old, new in v.patch_code)

    def originales(self, d, bloc):
        tiles, objs, *_ = self.lire_bloc(d, bloc)
        imgs = [self.rendre(tiles, w, h, ent) for (w, h, _, ent) in objs]
        v = bloc.variante
        if v and not self.variante_active(d, bloc):
            imgs[v.index] = imgs[v.remplace]          # the proposed image starts from a copy
        return imgs

    def png(self, projet, bloc, i):
        return os.path.join(projet, self.dossier, f'title_{bloc.numero}{i + 1}_{bloc.noms[i]}.png')

    def exporter(self, rom, projet, j):
        d = rom.original(FICHIER_TITRE)
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        n = 0
        for bloc in self.blocs:
            pal = palette_rgb15(d, M.ici(FICHIER_TITRE, bloc.palette[0] - BASE_TITRE), bloc.palette[1])
            for i, px in enumerate(self.originales(d, bloc)):
                path = self.png(projet, bloc, i)
                if not os.path.exists(path):
                    ecrire_png(px, pal, path); n += 1
        if n:
            j.ok(f'{self.titre}: {n} image(s) created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        if not os.path.isdir(os.path.join(projet, self.dossier)):
            return
        d = rom.original(FICHIER_TITRE)
        for bloc in self.blocs:
            try:
                self._importer_bloc(rom, mem, projet, j, d, bloc)
            except ErreurImage as ex:
                j.erreur(str(ex))

    def _importer_bloc(self, rom, mem, projet, j, d, bloc):
        pal = palette_rgb15(d, M.ici(FICHIER_TITRE, bloc.palette[0] - BASE_TITRE), bloc.palette[1])
        tiles, objs, src, size, desc, maps = self.lire_bloc(d, bloc)
        origs = self.originales(d, bloc)
        v = bloc.variante
        separe = v is not None and os.path.exists(self.png(projet, bloc, v.index))
        images, modifiees = [], []
        for i in range(len(bloc.noms)):
            path = self.png(projet, bloc, i)
            px = lire_png(path, pal, hauteur=HAUTEUR_TITRE * 8) if os.path.exists(path) else origs[i]
            if px != origs[i]:
                modifiees.append(os.path.basename(path))
            images.append(px)
        nouveau_code = separe and not self.variante_active(d, bloc)
        if not modifiees and not nouveau_code:
            return
        if v and not separe:
            w, h, _, ent = objs[v.index]
            images[v.index] = self.rendre(tiles, w, h, ent)         # original entry kept
        tset, cartes = self.coder(images)
        maxi = len(tiles) // 64
        if len(tset) > maxi or len(S.lzss_compress(b''.join(tset))) > size:
            idx = [i for i in range(len(bloc.noms)) if os.path.basename(self.png(projet, bloc, i)) in modifiees]

            def tient(pxs):
                essai = list(images)
                for i, px in zip(idx, pxs):
                    essai[i] = px
                ts = self.coder(essai)[0]
                return len(ts) <= maxi and len(S.lzss_compress(b''.join(ts))) <= size
            red = reduire([self.png(projet, bloc, i) for i in idx], pal, tient, j, [origs[i] for i in idx],
                          hauteur=HAUTEUR_TITRE * 8)
            if red is None:
                raise ErreurImage(f'block {bloc.numero}: images too heavy ({len(tset)} distinct tiles for '
                                  f'{maxi} maximum), even when reducing the colors: simplify the images '
                                  f'or reuse patterns')
            for i, px in zip(idx, red):
                images[i] = px
            tset, cartes = self.coder(images)
        else:
            for i in range(len(bloc.noms)):
                effacer_reduit(self.png(projet, bloc, i))
        raw = b''.join(tset)
        for idx, maxi, libelle in bloc.contraintes:
            tot = sum(cartes[i][0] for i in idx)
            if tot > maxi:
                raise ErreurImage(f'block {bloc.numero}: {libelle} too wide ({tot * 8} pixels for {maxi * 8} maximum)')
        j.ok(f'block {bloc.numero}: ' + (f'{noms_courts(modifiees)} modified' if modifiees else 'no image modified')
             + (' + separate menu START' if nouveau_code else ''))
        mem.noter(f'0BOOT block {bloc.numero}: distinct tiles', len(tset), len(tiles) // 64, 'tiles')
        region = min(o[2] for o in objs)
        zt = mem.declarer(M.ZoneFixe(f'0BOOT block {bloc.numero} tiles', FICHIER_TITRE, src, src + size, BASE_TITRE))
        zc = mem.declarer(M.ZoneFixe(f'0BOOT block {bloc.numero} maps', FICHIER_TITRE, region, src, BASE_TITRE))
        comp = S.lzss_compress(raw)

        def taille(ram, rom_, n=len(comp)):
            rom_.ecrire(FICHIER_TITRE, desc, struct.pack('>I', n), 'title screen')
        mem.demander(M.Bloc(f'0BOOT block {bloc.numero} tiles', comp, [zt.nom], apres=taille,
                            conseil='Images too detailed: simplify the drawings.'))
        blob = b''.join(struct.pack('>%dH' % len(e), *e) for w, h, e in cartes)

        def table(ram, rom_):
            p = ram
            for i, (w, h, e) in enumerate(cartes):
                rom_.ecrire(FICHIER_TITRE, maps + 8 * i, struct.pack('>HHI', w, h, p), 'title screen')
                p += 2 * len(e)
        mem.demander(M.Bloc(f'0BOOT block {bloc.numero} maps', blob, [zc.nom], apres=table,
                            conseil=f'Images too wide in total: {zc.capacite // (2 * HAUTEUR_TITRE) * 8} '
                                    f'pixels wide at most for this block.'))
        if separe:
            for o, old, new in v.patch_code:
                cur = struct.unpack('>H', d[_code_titre(o):_code_titre(o) + 2])[0]
                if cur not in (old, new):
                    raise ErreurImage('unexpected menu code, menu START not separated')
                rom.ecrire(FICHIER_TITRE, _code_titre(o), struct.pack('>H', new), 'title screen (code)')


# ============================================================================
# Intro (text banks)
# ============================================================================
TABLE_INTRO = 0x2C                   # 32-bit word of the bank header
TYPES_IGNORES = {0x0A}               # other format (names in small font): not handled

# Approximate colors read on screen (the palette is not in the files);
# the slots marked "unused" appear in no original image.
PALETTE_INTRO = [TRANSP, (210, 210, 210), (184, 184, 184), (168, 168, 168), (152, 152, 152),
                 (128, 128, 128), (255, 0, 0), (56, 56, 56), (0, 255, 0), (255, 255, 0), (255, 0, 255),
                 (152, 152, 176), (236, 236, 236), (128, 144, 144), (16, 16, 16), (96, 96, 96)]

# Legend (PROGRAM.514 / 515): palette read in the VDP2 color RAM of the "LONG AGO" dump (cell palette
# 8 + offset 0x70 = line 120; the tiles of the image were found in VRAM, then their pattern name).
# The 27 US images only use indices 0 (transparency), 12 (white) and 14 (near black); the Japanese
# version (same format, 12 shades of smooth text) also uses 1-5, 7, 11, 13 and 15. EXTRACT exports the
# US images (3 colors), the import accepts the 12 shades.
PALETTE_LEGENDE = [TRANSP, (216, 216, 216), (184, 184, 184), (168, 168, 168), (152, 152, 152),
                   (120, 120, 120), (248, 248, 0), (56, 56, 56), (0, 248, 248), (248, 0, 0),
                   (128, 0, 248), (88, 96, 88), (240, 240, 240), (128, 136, 136), (0, 0, 16), (0, 0, 0)]
INDICES_LEGENDE = (0, 1, 2, 3, 4, 5, 7, 11, 12, 13, 14, 15)    # the 12 shades used by the Japanese version


def table_intro(data):
    """[(index, header position, type, width, height, compressed size)] of a bank."""
    t = struct.unpack('>I', data[TABLE_INTRO:TABLE_INTRO + 4])[0] - M.RAM_BANQUE
    out, i, first = [], t, None
    while first is None or i < first:
        p = struct.unpack('>I', data[i:i + 4])[0]
        if p:
            o = p - M.RAM_BANQUE
            first = o if first is None else min(first, o)
            typ, w, h, cs = struct.unpack('>HBBH', data[o:o + 6])
            if typ not in TYPES_IGNORES and w and h:
                out.append(((i - t) // 4, o, typ, w, h, cs))
        i += 4
    return out


def intro_pixels(data, o, w, h, cs):
    raw = S.lzss_decompress(data[o + 6:o + 6 + cs], w * h * 32)[:w * h * 32]
    return assembler([[raw[(c * h + r) * 32:(c * h + r) * 32 + 32] for c in range(w)] for r in range(h)], w, h, 4)


def intro_coder(px, w, h):
    return b''.join(pixels_vers_tuile(px, r, c, 4) for c in range(w) for r in range(h))


class Intro:
    dossier = 'intro'
    titre = 'Intro'

    def __init__(self, entrees):
        self.entrees = entrees          # [(PNG name, bank, index in the table)]

    def _catalogue(self, rom, lire):
        """{name: (original pixels, w, h, [(bank, index)])}, duplicates being grouped."""
        tables = {f: {e[0]: e for e in table_intro(lire(f))} for f in M.BANQUES}
        ref = {f: {e[0]: e for e in table_intro(rom.original(f))} for f in M.BANQUES}
        empreintes = {}
        for f in M.BANQUES:
            for idx, (k, o, typ, w, h, cs) in ref[f].items():
                px = intro_pixels(rom.original(f), o, w, h, cs)
                cle = hashlib.sha1(repr((w, h, px)).encode()).hexdigest()
                empreintes.setdefault(cle, (px, w, h, []))[3].append((f, idx))
        cat = {}
        for nom, f, idx in self.entrees:
            k, o, typ, w, h, cs = ref[f][idx]
            px = intro_pixels(rom.original(f), o, w, h, cs)
            cle = hashlib.sha1(repr((w, h, px)).encode()).hexdigest()
            cat[nom] = empreintes[cle]
        return cat, tables, ref

    def exporter(self, rom, projet, j):
        cat, _, _ = self._catalogue(rom, rom.original)
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        n = 0
        for nom, (px, w, h, occ) in cat.items():
            path = os.path.join(projet, self.dossier, nom)
            if not os.path.exists(path):
                ecrire_png(px, PALETTE_INTRO, path); n += 1
        if n:
            j.ok(f'{self.titre}: {n} image(s) created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        dossier = os.path.join(projet, self.dossier)
        if not os.path.isdir(dossier):
            return
        cat, tables, ref = self._catalogue(rom, rom.lire)
        nmod = 0
        for nom, (orig, w, h, occ) in cat.items():
            path = os.path.join(dossier, nom)
            if not os.path.exists(path):
                continue
            try:
                px = lire_png(path, PALETTE_INTRO, taille=(w * 8, h * 8))
            except ErreurImage as ex:
                j.erreur(str(ex)); continue
            if px == orig:
                continue
            nmod += 1
            comp = S.lzss_compress(intro_coder(px, w, h))
            place = min(tables[f][idx][5] for f, idx in occ)
            if len(comp) > place:
                lourd = len(comp)
                red = reduire([path], PALETTE_INTRO,
                              lambda pxs: len(S.lzss_compress(intro_coder(pxs[0], w, h))) <= place,
                              j, [orig], taille=(w * 8, h * 8))
                if red is None:
                    j.erreur(f'{nom}: {octets(lourd)} bytes once compressed, for {octets(place)} of room, '
                             f'even when reducing the colors. Simplify it (shorter text, more regular flat areas).')
                    continue
                comp = S.lzss_compress(intro_coder(red[0], w, h))
            else:
                effacer_reduit(path)
            for f, idx in occ:
                k, o, typ, w2, h2, cs = tables[f][idx]           # current position (after the text)
                z = mem.declarer(M.ZoneFixe(f'{f.split("/")[-1]} {nom[:-4]}', f, o + 6, o + 6 + cs, M.RAM_BANQUE))

                def taille(ram, rom_, f=f, o=o, n=len(comp)):
                    rom_.ecrire(f, o + 4, struct.pack('>H', n), 'intro')
                mem.demander(M.Bloc(nom[:-4], comp, [z.nom], apres=taille,
                                    conseil='Image too detailed for the original room: simplify it '
                                            '(fewer different colors, more regular flat areas).'))
            j.ok(f'{nom}: modified ({octets(len(comp))} compressed bytes, '
                 f'{len(occ)} location(s): {", ".join(f.split(".")[-1] for f, _ in occ)})')
        if not nmod:
            j.info('no image modified')


# ============================================================================
# Combat (PROGRAM.004)
# ============================================================================
# Table of pointers (RAM) at 0x17A54 of PROGRAM.004 to images of the fight interface:
# [compressed size 16 bits][LZSS], 4 bits/pixel tiles stored row by row (the game transposes
# them when copying them to VRAM). Fixed dimensions; the recompressed image must fit in the room
# of the old one. The results sheet is an assembly of pieces (COMBAT PAY, BONUS,
# CAPTURE, digits...) placed by the game: redraw each word in its place, in its zone.
TABLE_COMBAT = 0x17A54
# The inscriptions (FIGHT, READY, GO!, K.O., W.K.O., CAPTURED) have their own palette (yellow outlined in
# blue or red, read in game): address in PROGRAM.004, 16 colors, like PALETTE_COMBAT.
PALETTE_INSCRIPTIONS = 0x244B6
NB_TABLE_COMBAT = 82                 # entries of the table (the last one is CAPTURED)
PALETTE_COMBAT = 0x24496             # palette of the yellow text of the fight interface (16 colors)


# Results screen drawn as displayed (fight_02_RESULTS_SCREEN.png, 96 x 128 pixels):
# one 16-pixel line per text, BONUS before the word (French order). The game does not place
# pixels but 8x8 tiles copied from the sheet (12 x 12 tiles, placed at x = 12 of the source
# map of 24 x 15 tiles), by the function 0x297F38 called from 0x298008 (PROGRAM.004).
# Each piece: (screen row, 1st column on screen, sheet row, 1st column of the
# sheet, width), in tiles. BONUS (5 tiles) exists only once in the sheet: it is taken
# from the BONUS PERFECT line, the other lines must have the same.
ECRAN_RESULTATS = 'fight_02_RESULTS_SCREEN.png'
LIGNES_ECRAN = ['COMBAT PAY', 'BONUS PERFECT', 'BONUS BHP', 'BONUS CAPTURE', 'BONUS FINISH',
                'BONUS SPECIAL', 'TOTAL', 'digits 0 to 9']
MORCEAUX_ECRAN = [
    (0, 0, 0, 0, 12),                  # COMBAT PAY
    (1, 0, 2, 0, 12),                  # BONUS PERFECT (the game copies the whole line)
    (2, 5, 8, 0, 4),                   # BHP
    (3, 5, 4, 0, 7),                   # CAPTURE
    (4, 5, 6, 0, 7),                   # FINISH
    (5, 5, 8, 4, 7),                   # SPECIAL
    (6, 0, 10, 0, 5),                  # TOTAL
] + [(7, d, 4 + 2 * (d // 5), 7 + d % 5, 1) for d in range(10)]     # chiffres (table 0x298300)
LIGNES_BONUS = [2, 3, 4, 5]            # lines whose first 5 tiles must equal BONUS PERFECT
# Sheet tiles kept from the original: separator line (row 10, columns 5 to 11).
GARDEES_FEUILLE = [(r, c) for r in (10, 11) for c in range(5, 12)]
# Code at 0x298008 (line drawing): (address in PROGRAM.004, original bytes, new ones, role)
# @(20,r15) is X+3 originally (BHP, TOTAL); it becomes X+5 and is also used for the words of the lines.
PATCH_RESULTATS = [
    (0x60E0, 'add #3,r0', 0x7003, 0x7005, 'position X+5 (mots, BHP)'),
    (0x60F2, 'mov.l @(20,r15),r5', 0x55F5, 0x65C3, 'TOTAL en X'),
    (0x616C, 'mov #19,r8', 0xE813, 0xE80C, 'BHP / BONUS : colonne source 12'),
    (0x6180, 'add #7,r5', 0x7507, 0x7500, 'BONUS (BHP line) at X'),
    (0x61DC, 'mov r12,r5', 0x65C3, 0x55F5, 'CAPTURE en X+5'),
    (0x61E4, 'add #7,r5', 0x7507, 0x7500, 'BONUS (CAPTURE line) at X'),
    (0x61E8, 'mov #19,r0', 0xE013, 0xE00C, 'BONUS : colonne source 12'),
    (0x623C, 'mov r12,r5', 0x65C3, 0x55F5, 'FINISH en X+5'),
    (0x6244, 'add #7,r5', 0x7507, 0x7500, 'BONUS (FINISH line) at X'),
    (0x6248, 'mov #19,r0', 0xE013, 0xE00C, 'BONUS : colonne source 12'),
    (0x6290, 'mov #12,r0', 0xE00C, 0xE010, 'SPECIAL : colonne source 16'),
    (0x629E, 'mov r12,r5', 0x65C3, 0x55F5, 'SPECIAL en X+5'),
    (0x62A6, 'add #7,r5', 0x7507, 0x7500, 'BONUS (SPECIAL line) at X'),
    (0x62AA, 'mov #19,r0', 0xE013, 0xE00C, 'BONUS : colonne source 12'),
]


def _copier(src, sy, sx, dst, dy, dx, w, h):
    for y in range(h):
        dst[dy + y][dx:dx + w] = src[sy + y][sx:sx + w]


def ecran_vers_feuille(ecran, feuille_origine):
    """Screen pixels (96 x 128) -> sheet pixels (96 x 96)."""
    f = [list(r) for r in feuille_origine]
    for r in range(12):
        for c in range(12):
            if (r, c) not in GARDEES_FEUILLE:
                _copier([[0] * 8] * 8, 0, 0, f, r * 8, c * 8, 8, 8)
    for le, ce, rf, cf, w in MORCEAUX_ECRAN:
        _copier(ecran, le * 16, ce * 8, f, rf * 8, cf * 8, w * 8, 16)
    return f


def feuille_vers_ecran(f):
    """Original (English) sheet -> screen to edit, English words put back in French order.
    In English the B of BONUS starts 3 pixels before its tile (x 53): it is realigned."""
    e = [[0] * 96 for _ in range(128)]
    _copier(f, 0, 0, e, 0, 0, 96, 16)                                   # COMBAT PAY
    for le in [1] + LIGNES_BONUS:
        _copier(f, 16, 53, e, le * 16, 0, 40, 16)                       # BONUS
    for le, rf in ((1, 2), (3, 4), (4, 6), (5, 8)):
        _copier(f, rf * 8, 0, e, le * 16, 40, 53, 16)                   # PERFECT, CAPTURE...
    _copier(f, 64, 56, e, 32, 40, 29, 16)                               # BHP
    _copier(f, 80, 0, e, 96, 0, 40, 16)                                 # TOTAL
    for d in range(10):
        _copier(f, (4 + 2 * (d // 5)) * 8, (7 + d % 5) * 8, e, 112, d * 8, 8, 16)
    return e


def verifier_ecran(px, j):
    """Warns about screen tiles that will be ignored or replaced."""
    def zone(le, c0, c1):
        return [row[c0 * 8:c1 * 8] for row in px[le * 16:le * 16 + 16]]
    ref = zone(1, 0, 5)
    autres = [LIGNES_ECRAN[le] for le in LIGNES_BONUS if zone(le, 0, 5) != ref]
    if autres:
        j.attention(f'{ECRAN_RESULTATS}: the BONUS differs from that of BONUS PERFECT on: '
                    f'{", ".join(autres)}. The game has only one: the BONUS PERFECT one is used everywhere.')
    for le, c0, c1, quoi in ((2, 9, 12, 'BONUS BHP beyond 4 tiles after BONUS'),
                             (6, 5, 12, 'TOTAL beyond 5 tiles'),
                             (7, 10, 12, 'digits beyond 9')):
        if any(any(v for v in row) for row in zone(le, c0, c1)):
            j.attention(f'{ECRAN_RESULTATS}: drawing ignored ({quoi}, x {c0 * 8} to {c1 * 8 - 1}).')


class Combat:
    dossier = 'fight'
    titre = 'Fight'
    fin_table = NB_TABLE_COMBAT     # the last image before this entry keeps its original end

    def __init__(self, entrees):
        self.entrees = entrees          # [(PNG name, no. in the table, width in tiles)]

    @staticmethod
    def _palette(d, nom):
        adr = PALETTE_COMBAT if nom in ('fight_01_WINNER.png', 'fight_02_RESULTS.png') else PALETTE_INSCRIPTIONS
        return palette_unique(palette_rgb15(d, M.ici(M.P004, adr), 16))

    @staticmethod
    def _lire(d, k, w):
        t = M.ici(M.P004, TABLE_COMBAT)
        o = struct.unpack('>I', d[t + 4 * k:t + 4 * k + 4])[0] - M.RAM_P004
        cs = struct.unpack('>H', d[o:o + 2])[0]
        raw = S.lzss_decompress(d[o + 2:o + 2 + cs])
        n = len(raw) // 32
        h = n // w
        px = assembler([[raw[(r * w + c) * 32:(r * w + c) * 32 + 32] for c in range(w)] for r in range(h)], w, h, 4)
        return px, o, cs, w, h, len(raw)

    @staticmethod
    def _coder(px, w, h):
        return S.lzss_compress(b''.join(pixels_vers_tuile(px, r, c, 4) for r in range(h) for c in range(w)))

    @staticmethod
    def _total(comps):
        """Room taken by the rewritten images ([16-bit size][LZSS], aligned on 2)."""
        n = 0
        for c in comps:
            n += n % 2 + 2 + len(c)
        return n

    def exporter(self, rom, projet, j):
        d = rom.original(M.P004)
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        n = 0
        for nom, k, w in self.entrees:
            pal = self._palette(d, nom)
            path = os.path.join(projet, self.dossier, nom)
            h = len(self._lire(d, k, w)[0]) // 8
            if nom == 'fight_02_RESULTS.png':
                # The raw sheet is no longer exported: fight_02_RESULTS_SCREEN.png is edited.
                orig = self._lire(d, k, w)[0]
                ecran = os.path.join(projet, self.dossier, ECRAN_RESULTATS)
                existait = os.path.exists(ecran)
                if not existait:
                    ecrire_png(feuille_vers_ecran(orig), pal, ecran); n += 1
                if os.path.exists(path):
                    try:
                        modifiee = lire_png(path, pal, taille=(w * 8, h * 8)) != orig
                    except ErreurImage:
                        modifiee = True
                    if existait or not modifiee:
                        os.remove(path)
                        j.info(f'{nom} deleted ({ECRAN_RESULTATS} replaces it)')
                    else:
                        j.attention(f'{nom} kept: it contains changes and {ECRAN_RESULTATS} was just '
                                    f'created from the original. Transfer the changes to the screen then '
                                    f'delete the sheet.')
            elif not os.path.exists(path):
                ecrire_png(self._lire(d, k, w)[0], pal, path); n += 1
        if n:
            j.ok(f'{self.titre}: {n} image(s) created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        """The FIGHT images follow one another in PROGRAM.004: their room is pooled (an image
        can grow if another shrinks), then they are rewritten one after the other and the table fixed."""
        dossier = os.path.join(projet, self.dossier)
        if not os.path.isdir(dossier):
            return
        d = rom.original(M.P004)
        pals = []                                    # palette of each modified image (like mods)
        blocs, mods, erreur = [], [], False          # mods: [(no. in blocs, path, original, w, h, original size)]
        conv = {}                                    # path -> pixels of the PNG to pixels of the sheet
        ecran = os.path.join(dossier, ECRAN_RESULTATS)
        for nom, k, w in sorted(self.entrees, key=lambda e: e[1]):
            orig, o, cs, w, h, _ = self._lire(d, k, w)
            pal = self._palette(d, nom)
            comp = d[o + 2:o + 2 + cs]
            path = os.path.join(dossier, nom)
            if nom == 'fight_02_RESULTS.png' and os.path.exists(ecran):
                try:
                    pe = lire_png(ecran, pal, taille=(96, 128))
                except ErreurImage as ex:
                    j.erreur(str(ex)); erreur = True; continue
                verifier_ecran(pe, j)
                try:
                    feuille_modifiee = os.path.exists(path) and lire_png(path, pal, taille=(w * 8, h * 8)) != orig
                except ErreurImage:
                    feuille_modifiee = True
                if feuille_modifiee:
                    j.attention(f'{nom} is ignored: {ECRAN_RESULTATS} replaces it (delete it to '
                                f'go back to the sheet).')
                conv[ecran] = lambda px, orig=orig: ecran_vers_feuille(px, orig)
                comp = self._coder(conv[ecran](pe), w, h)
                mods.append((len(blocs), ecran, orig, w, h, cs)); pals.append(pal)
                self._patcher_resultats(rom, d, j)
            elif os.path.exists(path):
                try:
                    px = lire_png(path, pal, taille=(w * 8, h * 8))
                except ErreurImage as ex:
                    j.erreur(str(ex)); erreur = True; continue
                if px != orig:
                    comp = self._coder(px, w, h)
                    mods.append((len(blocs), path, orig, w, h, cs)); pals.append(pal)
            blocs.append([k, o, comp])
        if erreur or not mods:
            if not mods and not erreur:
                j.info('no image modified')
            return
        ks = [k for k, _, _ in blocs]
        if ks != list(range(ks[0], ks[0] + len(ks))):
            j.erreur('fight images not consecutive in PROGRAM.004'); return
        debut = blocs[0][1]
        t = M.ici(M.P004, TABLE_COMBAT)
        if ks[-1] + 1 < self.fin_table:
            fin = struct.unpack('>I', d[t + 4 * (ks[-1] + 1):t + 4 * (ks[-1] + 2)])[0] - M.RAM_P004
        else:                       # last entry of the table: it keeps its original end
            fin = blocs[-1][1] + 2 + struct.unpack('>H', d[blocs[-1][1]:blocs[-1][1] + 2])[0]
        place = fin - debut
        if self._total(c for _, _, c in blocs) > place:
            def avec(pxs):
                comps = [c for _, _, c in blocs]
                for (i, path, _, w, h, _), px in zip(mods, pxs):
                    comps[i] = self._coder(conv[path](px) if path in conv else px, w, h)
                return comps
            red = reduire([m[1] for m in mods], pals, lambda pxs: self._total(avec(pxs)) <= place, j,
                          [m[2] for m in mods], taille=None)
            if red is None:
                j.erreur(f'Fight images too detailed: {octets(self._total(c for _, _, c in blocs))} bytes '
                         f'once compressed, for {octets(place)} of room in total, even when reducing the '
                         f'colors. Simplify them (more regular flat areas, fewer shades).')
                return
            for b, c in zip(blocs, avec(red)):
                b[2] = c
        else:
            for m in mods:
                effacer_reduit(m[1])
        zone = bytearray()
        for k, o, comp in blocs:
            zone += bytes(len(zone) % 2)
            rom.ecrire(M.P004, t + 4 * k, struct.pack('>I', M.RAM_P004 + debut + len(zone)), 'combat')
            zone += struct.pack('>H', len(comp)) + comp
        mem.noter('P004 fight images', len(zone), place)
        nmod = [f'{os.path.basename(path)} ({octets(len(blocs[i][2]))} compressed bytes, {octets(cs)} originally)'
                for i, path, _, _, _, cs in mods]
        rom.ecrire(M.P004, debut, bytes(zone) + bytes(fin - debut - len(zone)), 'fight')
        for m in nmod:
            j.ok(f'{m}')

    @staticmethod
    def _patcher_resultats(rom, d, j):
        """Results screen code: BONUS before the word (see PATCH_RESULTATS)."""
        for adr, _, avant, apres, _ in PATCH_RESULTATS:
            adr = M.ici(M.P004, adr)
            if struct.unpack('>H', d[adr:adr + 2])[0] != avant:
                j.erreur(f'PROGRAM.004 unexpected at {adr:#x}: results code not modified.')
                return
        for adr, _, _, apres, _ in PATCH_RESULTATS:
            rom.ecrire(M.P004, M.ici(M.P004, adr), struct.pack('>H', apres), 'combat')
        j.ok(f'{ECRAN_RESULTATS}: "BONUS + word" layout enabled (results code modified)')


# ============================================================================
# Game Over (PROGRAM.496)
# ============================================================================
# PROGRAM.496 is loaded in RAM 0x06030000. Table of pointers of the code at 0x0A88:
# [..., number of colors, compressed size (0x0AA4), palette, tiles, header].
# The map (1 word = tile no. x 2, 0 = empty cell) stays in place; tile 0 must stay empty.
FICHIER_GAMEOVER = 'D_SAVIOR/PROGRAM.496'
RAM_GAMEOVER = 0x06030000


class GameOver:
    dossier = 'gameover'
    titre = 'Game Over'
    nom = 'gameover_01_GARIAN_VANQUISHED.png'
    palette, couleurs = 0x2AD88, 124
    carte, largeur, hauteur = 0x2AE80, 84, 29
    tuiles, fin_tuiles = 0x2C188, 0x3073E          # 0x45B6 compressed bytes at most
    champ_taille = 0x0AA4

    def _lire(self, d):
        cs = struct.unpack('>I', d[self.champ_taille:self.champ_taille + 4])[0]
        raw = S.lzss_decompress(d[self.tuiles:self.tuiles + cs])
        n, w, h = len(raw) // 64, self.largeur, self.hauteur
        ent = struct.unpack('>%dH' % (w * h), d[self.carte:self.carte + 2 * w * h])
        px = assembler([[raw[ent[r * w + c] // 2 * 64:ent[r * w + c] // 2 * 64 + 64] for c in range(w)]
                        for r in range(h)], w, h, 8)
        return px, n

    def _coder(self, px):
        """Pixels -> (distinct tiles, tile 0 staying empty; map)."""
        tset, index, ent = [bytes(64)], {bytes(64): 0}, []
        for r in range(self.hauteur):
            for c in range(self.largeur):
                t = pixels_vers_tuile(px, r, c, 8)
                if t not in index:
                    index[t] = len(tset); tset.append(t)
                ent.append(index[t] * 2)
        return tset, ent

    def exporter(self, rom, projet, j):
        d = rom.original(FICHIER_GAMEOVER)
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        path = os.path.join(projet, self.dossier, self.nom)
        if not os.path.exists(path):
            ecrire_png(self._lire(d)[0], palette_rgb15(d, self.palette, self.couleurs), path)
            j.ok(f'{self.titre}: 1 image created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        path = os.path.join(projet, self.dossier, self.nom)
        if not os.path.exists(path):
            return
        d = rom.original(FICHIER_GAMEOVER)
        orig, n_orig = self._lire(d)
        w, h = self.largeur, self.hauteur
        pal = palette_rgb15(d, self.palette, self.couleurs)
        try:
            px = lire_png(path, pal, taille=(w * 8, h * 8))
        except ErreurImage as ex:
            j.erreur(str(ex)); return
        if px == orig:
            j.info('no image modified'); return
        place = self.fin_tuiles - self.tuiles
        tset, ent = self._coder(px)
        comp = S.lzss_compress(b''.join(tset)) if len(tset) <= n_orig else None
        if comp is None or len(comp) > place:
            def tient(pxs):
                ts = self._coder(pxs[0])[0]
                return len(ts) <= n_orig and len(S.lzss_compress(b''.join(ts))) <= place
            red = reduire([path], pal, tient, j, [orig], taille=(w * 8, h * 8))
            if red is None:
                j.erreur(f'{self.nom}: too heavy ({len(tset)} distinct tiles for {n_orig} maximum'
                         + (f', {octets(len(comp))} compressed bytes for {octets(place)}' if comp else '')
                         + '), even when reducing the colors: simplify the image (shorter text, '
                         'more empty cells)'); return
            tset, ent = self._coder(red[0])
            comp = S.lzss_compress(b''.join(tset))
        else:
            effacer_reduit(path)
        mem.noter('496 Game Over: distinct tiles', len(tset), n_orig, 'tiles')
        z = mem.declarer(M.ZoneFixe('496 Game Over tiles', FICHIER_GAMEOVER, self.tuiles, self.fin_tuiles,
                                    RAM_GAMEOVER))

        def taille(ram, rom_, n=len(comp)):
            rom_.ecrire(FICHIER_GAMEOVER, self.champ_taille, struct.pack('>I', n), 'game over')
        mem.demander(M.Bloc('496 Game Over tiles', comp, [z.nom], apres=taille,
                            conseil='Game Over image too detailed: simplify it '
                                    '(more regular flat areas, fewer shades).'))
        rom.ecrire(FICHIER_GAMEOVER, self.carte, struct.pack('>%dH' % len(ent), *ent), 'game over')
        j.ok(f'{self.nom}: modified ({len(tset)} tiles, {octets(len(comp))} compressed bytes '
             f'for {octets(self.fin_tuiles - self.tuiles)} of room)')


# ============================================================================
# Hidden mini-game (PROGRAM.495)
# ============================================================================
# PROGRAM.495 is loaded in RAM 0x060A0000. Table of the code at 0x34FC: (size + palette, VRAM address,
# image); for the title: 0x15660 = [32-bit compressed size][256 colors], LZSS image at 0x11EFC,
# just before. Color 0 (black) is a real color here.
FICHIER_MINIJEU = 'D_SAVIOR/PROGRAM.495'
RAM_MINIJEU = 0x060A0000


class MiniJeuTitre:
    dossier = 'minigame'
    titre = 'Hidden mini-game: title image'
    nom = 'minigame_title.png'
    image, champ_taille = 0x11EFC, 0x15660          # the image goes up to the size field
    largeur, hauteur = 256, 128

    def _palette(self, d):
        pal = palette_rgb15(d, self.champ_taille + 4, 256)
        c = struct.unpack('>H', d[self.champ_taille + 4:self.champ_taille + 6])[0]
        pal[0] = ((c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, ((c >> 10) & 31) * 255 // 31)
        return pal

    def _lire(self, d):
        cs = struct.unpack('>I', d[self.champ_taille:self.champ_taille + 4])[0]
        raw = S.lzss_decompress(d[self.image:self.image + cs], self.largeur * self.hauteur)
        W = self.largeur
        return [list(raw[y * W:(y + 1) * W]) for y in range(self.hauteur)]

    def exporter(self, rom, projet, j):
        d = rom.original(FICHIER_MINIJEU)
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        path = os.path.join(projet, self.dossier, self.nom)
        if not os.path.exists(path):
            ecrire_png(self._lire(d), self._palette(d), path, transparent=False)    # full picture: index 0 is black
            j.ok(f'{self.titre}: 1 image created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        path = os.path.join(projet, self.dossier, self.nom)
        if not os.path.exists(path):
            return
        d = rom.original(FICHIER_MINIJEU)
        orig, pal = self._lire(d), self._palette(d)
        taille = (self.largeur, self.hauteur)
        try:
            px = lire_png(path, pal, taille=taille, fond=pal[0])
        except ErreurImage as ex:
            j.erreur(str(ex)); return
        if px == orig:
            j.info('no image modified'); return
        place = self.champ_taille - self.image
        comp = S.lzss_compress(bytes(v for row in px for v in row))
        if len(comp) > place:
            def tient(pxs):
                return len(S.lzss_compress(bytes(v for row in pxs[0] for v in row))) <= place
            red = reduire([path], pal, tient, j, [orig], taille=taille, fond=pal[0])
            if red is None:
                j.erreur(f'{self.nom}: too heavy ({octets(len(comp))} compressed bytes for '
                         f'{octets(place)}), even when reducing the colors: simplify the image'); return
            comp = S.lzss_compress(bytes(v for row in red[0] for v in row))
        else:
            effacer_reduit(path)
        z = mem.declarer(M.ZoneFixe('495 title image', FICHIER_MINIJEU, self.image, self.champ_taille,
                                    RAM_MINIJEU))

        def ecrire_taille(ram, rom_, n=len(comp)):
            rom_.ecrire(FICHIER_MINIJEU, self.champ_taille, struct.pack('>I', n), 'mini-jeu')
        mem.demander(M.Bloc('495 title image', comp, [z.nom], apres=ecrire_taille,
                            conseil='Mini-game title image too detailed: simplify it.'))
        j.ok(f'{self.nom}: modified ({octets(len(comp))} compressed bytes for {octets(place)} of room)')


# ============================================================================
# Names under the fight portraits (PROGRAM.507 / 508 / 509 / 517 banks)
# ============================================================================
# "GARIAN VS BOY" screen: each name is an 80 x 16 pixel image, 2 bits/pixel uncompressed,
# row by row (high bit = left pixel), 320 bytes. 32-bit word at 0x38 of each bank:
# header [16-bit width][height][bits/pixel][1st no.][32-bit RAM address of the images]. The no. of the
# name of each opponent is byte 10 of its record (PROGRAM.004, 16-byte table at 0x15200);
# the code 0x2A2CF0 draws the image. Each bank (chapter) has its own list: the same name (BOY...)
# appears several times; a single PNG replaces it everywhere. Fixed size, nothing to relocate.
# 0 = background, 1 = dark outline, 2 = inside of the letters, 3 = light edge.
NOMS_BANQUES = {
    'D_SAVIOR/PROGRAM.507': ['GARIAN', 'F-BILAN', 'BOY', 'DUNBAR', 'BIOS', 'BRUNO', 'DURAN', 'LANCE', 'MAX',
                             'LAYIAN_GUARD', 'MORGAN', 'DOC', 'JOE', 'BILAN', 'M-BILAN', 'MUSASHI', 'BOOTH',
                             'FOOTH', 'WOOTH', 'MATT', 'EVILSIZER', 'KURTLIEGEN', 'VANCANE'],
    'D_SAVIOR/PROGRAM.508': ['GARIAN', 'BILAN', 'BOY', 'BIOS', 'DOC', 'LANCE', 'BOOTH', 'FOOTH', 'WOOTH', 'MATT',
                             'EVILSIZER', 'DUCTER', 'MAX', 'KAY', 'KURTLIEGEN', 'COMMANDER', 'JOE', 'MUSASHI',
                             'COPPER', 'GOLDEN', 'BILANIUM_MONSTER', 'TRACY', 'DRIZZIT', 'BIOS', 'DURAN',
                             'GALLON', 'VANCANE', 'KAY'],
    'D_SAVIOR/PROGRAM.509': ['GARIAN', 'BILAN', 'BOY', 'BIOS', 'BIOS', 'ELEPHANT', 'JJ', 'MUSASHI', 'INDIGO',
                             'KURTLIEGEN', 'BRUNO', 'BILAN', 'DEBOSE', 'BLADE', 'MEG', 'SEAN', 'M-BILAN'],
    'D_SAVIOR/PROGRAM.517': ['GARIAN', 'INDIGO', 'BOY', 'ORION', 'BEAU', 'SHERRY', 'KIWI', 'JJ', 'DEBOSE',
                             'BLADE', 'SEAN', 'MEG', 'KAY', 'TRACY', 'GALLON', 'DURAN', 'WOOTH', 'EVILSIZER',
                             'MIRANDA'],
}
PALETTE_NOMS = [TRANSP, (48, 48, 48), (240, 240, 240), (150, 150, 150)]
COPIE_517 = 0x27000                  # PROGRAM.004 contains a copy of PROGRAM.517 (see textes.py)


class NomsCombat:
    dossier = 'names'
    titre = 'Fighter names (VS screen)'
    largeur, hauteur = 80, 16
    taille = 320                         # 80 x 16 pixels x 2 bits

    def _images(self, d):
        """Address (in the file) of the 1st image of a bank."""
        p = struct.unpack('>I', d[0x38:0x3C])[0] - M.RAM_BANQUE
        w, h, bpp = struct.unpack('>3H', d[p:p + 6])
        if (w, h, bpp) != (self.largeur, self.hauteur, 2):
            raise ValueError(f'unexpected header ({w}x{h}, {bpp} bits)')
        return struct.unpack('>I', d[p + 8:p + 12])[0] - M.RAM_BANQUE

    def _pixels(self, b):
        return [[(b[(y * 80 + x) // 4] >> (6 - 2 * (x % 4))) & 3 for x in range(80)] for y in range(16)]

    @staticmethod
    def _coder(px):
        return bytes((row[x] << 6) | (row[x + 1] << 4) | (row[x + 2] << 2) | row[x + 3]
                     for row in px for x in range(0, 80, 4))

    def _catalogue(self, rom):
        """{PNG name: (original pixels, [(bank, no.)])}, one entry per different image."""
        cat, par_image = {}, {}
        for f, noms in NOMS_BANQUES.items():
            d = rom.original(f)
            base = self._images(d)
            n = (len(d.rstrip(b'\x00')) - base) // self.taille
            if n != len(noms):
                noms = [f'{f[-3:]}_{i:02d}' for i in range(n)]
            for i, nom in enumerate(noms):
                b = d[base + i * self.taille:base + (i + 1) * self.taille]
                if b in par_image:
                    cat[par_image[b]][1].append((f, i)); continue
                png, k = f'name_{nom}.png', 2
                while png in cat:
                    png, k = f'name_{nom}_{k}.png', k + 1
                par_image[b] = png
                cat[png] = (self._pixels(b), [(f, i)])
        return cat

    def exporter(self, rom, projet, j):
        dossier = os.path.join(projet, self.dossier)
        os.makedirs(dossier, exist_ok=True)
        n = 0
        for png, (px, occ) in self._catalogue(rom).items():
            path = os.path.join(dossier, png)
            if not os.path.exists(path):
                ecrire_png(px, PALETTE_NOMS, path); n += 1
        if n:
            j.ok(f'{self.titre}: {n} image(s) created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        dossier = os.path.join(projet, self.dossier)
        if not os.path.isdir(dossier):
            return
        nmod = 0
        for png, (orig, occ) in self._catalogue(rom).items():
            path = os.path.join(dossier, png)
            if not os.path.exists(path):
                continue
            try:
                px = lire_png(path, PALETTE_NOMS, taille=(self.largeur, self.hauteur))
            except ErreurImage as ex:
                j.erreur(str(ex)); continue
            if px == orig:
                continue
            nmod += 1
            donnees = self._coder(px)
            for f, i in occ:
                base = self._images(rom.lire(f))          # current position (the text may have shifted it)
                rom.ecrire(f, base + i * self.taille, donnees, 'fight names')
            j.ok(f'{png}: modified ({len(occ)} location(s): '
                 f'{", ".join(f"{f[-3:]} no. {i}" for f, i in occ)})')
        copie = (M.BANQUES[3], M.P004, M.ici(M.P004, COPIE_517))
        if nmod and copie not in mem.miroirs:
            mem.miroir(*copie)
        if not nmod:
            j.info('no image modified')


# ============================================================================
# CAPTURE CHANCE (PROGRAM.007)
# ============================================================================
# PROGRAM.007 is loaded in RAM 0x06060000. Header: [32-bit start of the stream][end of the stream]. The stream is
# an LZSS different from the other images: 8-bit flags (bit at 1 = byte copied), otherwise
# 2 bytes [b0][b1]: distance = b0 | (b1 >> 4) << 8 back in the output (distance 0 = end),
# length = (b1 & 15) + 3. It decompresses 69,280 bytes, copied as they are to VDP1 VRAM 0x58000
# (fight effect sprites). CAPTURE CHANCE is a 120 x 32 sprite, 4 bits/pixel row by row
# (no tiles), at offset 0x9430 of this output. Its palette (table of 16 VDP1 colors) is
# in the file at 0x7B64; indices 6 to 14 (rainbow) are animated by the game.
FICHIER_CAPTURE = 'D_SAVIOR/PROGRAM.007'
RAM_CAPTURE = 0x06060000
DEBUT_CAPTURE = 0x9430               # offset of the sprite in the decompressed output
PALETTE_CAPTURE = 0x7B64             # in PROGRAM.007


def lzss7_decompress(src, i=8, limite=1 << 22):
    """(output, position after the end of the stream), or None if the stream is invalid."""
    out = bytearray()
    while len(out) < limite:
        if i >= len(src):
            return None
        fl = src[i]; i += 1
        for b in range(8):
            if i >= len(src):
                return None
            if fl >> b & 1:
                out.append(src[i]); i += 1
            else:
                if i + 1 >= len(src):
                    return None
                b0, b1 = src[i], src[i + 1]; i += 2
                pos = b0 | ((b1 >> 4) << 8)
                if pos == 0:
                    return bytes(out), i
                if pos > len(out):
                    return None
                for _ in range((b1 & 15) + 3):
                    out.append(out[-pos])
    return None


def lzss7_compress(data):
    """Minimum-size stream (optimal parsing) with end mark (distance 0).
    The longest match of each position is searched with bytes.rfind (C speed) in the 4,095 bytes
    before it, then extended byte by byte: same result as a full search, about 20 times faster
    (0.3 s instead of 7 s for CAPTURE CHANCE, which made GENERATE look blocked)."""
    n = len(data)
    longueur, dist = [0] * n, [0] * n
    rfind = data.rfind
    for i in range(n - 2):
        lo = i - 4095 if i > 4095 else 0
        p = rfind(data[i:i + 3], lo, i + 2)          # start <= i - 1 (overlapping copies are allowed)
        if p < 0:
            continue
        k = 3
        while k < 18 and i + k < n:
            if data[p + k] == data[i + k]:
                k += 1
                continue
            q = rfind(data[i:i + k + 1], lo, i + k)
            if q < 0:
                break
            p, k = q, k + 1
        longueur[i], dist[i] = k, i - p
    cout = [0] * (n + 1)
    choix = [0] * n
    for i in range(n - 1, -1, -1):
        c, ch = 9 + cout[i + 1], 0
        for ln in range(3, longueur[i] + 1):
            if 17 + cout[i + ln] < c:
                c, ch = 17 + cout[i + ln], ln
        cout[i], choix[i] = c, ch
    items, i = [], 0
    while i < n:
        ln = choix[i]
        if ln == 0:
            items.append((1, data[i])); i += 1
        else:
            items.append((0, (dist[i], ln))); i += ln
    items.append((0, (0, 3)))
    out = bytearray()
    for g in range(0, len(items), 8):
        grp = items[g:g + 8]
        out.append(sum(b << k for k, (b, _) in enumerate(grp)))
        for b, v in grp:
            if b:
                out.append(v)
            else:
                dist, ln = v
                out += bytes((dist & 255, ((dist >> 8) << 4) | (ln - 3)))
    return bytes(out)


class CaptureChance:
    dossier = 'fight'
    titre = 'Fight: CAPTURE CHANCE'
    nom = 'fight_12_CAPTURE_CHANCE.png'
    largeur, hauteur = 120, 32

    @staticmethod
    def _palette(d):
        return palette_unique(palette_rgb15(d, PALETTE_CAPTURE, 16))

    def _flux(self, d):
        """(decompressed output, size of the stream, room available)."""
        debut, fin = struct.unpack('>2I', d[:8])
        if debut != RAM_CAPTURE + 8:
            raise ErreurImage('unexpected PROGRAM.007 (start of the stream)')
        r = lzss7_decompress(d)
        if r is None or r[1] != fin - RAM_CAPTURE or r[0][DEBUT_CAPTURE:DEBUT_CAPTURE + 2] != b'\x0f\x51':
            raise ErreurImage('PROGRAM.007 inattendu (flux de CAPTURE CHANCE)')
        return r[0], r[1] - 8, fin - RAM_CAPTURE - 8

    def _pixels(self, out):
        W = self.largeur
        b = out[DEBUT_CAPTURE:DEBUT_CAPTURE + W * self.hauteur // 2]
        return [[(b[(y * W + x) // 2] >> (4 if x % 2 == 0 else 0)) & 15 for x in range(W)]
                for y in range(self.hauteur)]

    @staticmethod
    def _octets(px):
        return bytes((row[x] << 4) | row[x + 1] for row in px for x in range(0, len(row), 2))

    def exporter(self, rom, projet, j):
        path = os.path.join(projet, self.dossier, self.nom)
        if os.path.exists(path):
            return
        try:
            d = rom.original(FICHIER_CAPTURE)
            out = self._flux(d)[0]
        except (ErreurImage, KeyError) as ex:
            j.attention(f'{self.titre}: not exported ({ex})'); return
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        ecrire_png(self._pixels(out), self._palette(d), path)
        j.ok(f'{self.titre}: 1 image created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        path = os.path.join(projet, self.dossier, self.nom)
        if not os.path.exists(path):
            return
        try:
            d = rom.original(FICHIER_CAPTURE)
            out, taille, place = self._flux(d)
        except (ErreurImage, KeyError) as ex:
            j.erreur(f'{self.nom} : {ex}'); return
        pal, orig = self._palette(d), self._pixels(out)
        taille_png = (self.largeur, self.hauteur)
        try:
            px = lire_png(path, pal, taille=taille_png)
        except ErreurImage as ex:
            j.erreur(str(ex)); return
        if px == orig:
            return

        def comprime(p):
            nouveau = bytearray(out)
            nouveau[DEBUT_CAPTURE:DEBUT_CAPTURE + len(self._octets(p))] = self._octets(p)
            return lzss7_compress(bytes(nouveau))
        comp = comprime(px)
        if len(comp) > place:
            red = reduire([path], pal, lambda pxs: len(comprime(pxs[0])) <= place, j, [orig], taille=taille_png)
            if red is None:
                j.erreur(f'{self.nom}: {octets(len(comp))} compressed bytes for {octets(place)} of room, even when '
                         f'reducing the colors. Simplify it (more regular flat areas).')
                return
            comp = comprime(red[0])
        else:
            effacer_reduit(path)
        rom.ecrire(FICHIER_CAPTURE, 8, comp + bytes(place - len(comp)), 'capture chance')
        j.ok(f'{self.nom}: modified ({octets(len(comp))} compressed bytes for {octets(place)} of room)')


# ============================================================================
# Legend of Bilano (PROGRAM.514 / 515)
# ============================================================================
# Story told over the frescoes ("Long ago, on the seventh moon of the Lavian calendar year 280...").
# These texts are IMAGES, not text: each file is loaded in RAM 0x2B9000 (instead of the dialogue
# bank) during the scene. Header: 0xFF000000, +4 = table of the groups (sequences of (image no.,
# duration) ended by 0xFFFF 0x0009), +8 = table of the pointers to the images. Same image format as
# the intro: [16-bit type][width][height in tiles][16-bit compressed size][LZSS], 4 bits/pixel
# tiles column by column, 32 tiles wide. Fixed dimensions; the recompressed image must fit in the
# room of the old one. 514: 16 images, 515: 11 images.
FICHIERS_LEGENDE = ['D_SAVIOR/PROGRAM.514', 'D_SAVIOR/PROGRAM.515']


def table_legende(data):
    """[(index, header position, width, height, compressed size)] of PROGRAM.514 / 515."""
    if data[:4] != b'\xff\x00\x00\x00':
        raise ErreurImage('PROGRAM.514/515: unexpected header')
    t = struct.unpack('>I', data[8:12])[0] - M.RAM_BANQUE
    out, i, first = [], t, None
    while first is None or i < first:
        p = struct.unpack('>I', data[i:i + 4])[0]
        if p >> 16 != M.RAM_BANQUE >> 16:
            break
        o = p - M.RAM_BANQUE
        first = o if first is None else min(first, o)
        typ, w, h, cs = struct.unpack('>HBBH', data[o:o + 6])
        out.append(((i - t) // 4, o, w, h, cs))
        i += 4
    return out


def nom_legende(f, k):
    return f'legend_{f[-3:]}_{k + 1:02d}.png'


class Legende:
    dossier = 'legend'
    titre = 'Legend (514 / 515)'

    @staticmethod
    def _bloc(d, o, px, w, h):
        """Image block (header of the original, new size, LZSS) aligned on 2 bytes."""
        comp = S.lzss_compress(intro_coder(px, w, h))
        bloc = d[o:o + 4] + struct.pack('>H', len(comp)) + comp
        return bloc + bytes(len(bloc) & 1)

    def exporter(self, rom, projet, j):
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        n = 0
        for f in FICHIERS_LEGENDE:
            d = rom.original(f)
            for k, o, w, h, cs in table_legende(d):
                path = os.path.join(projet, self.dossier, nom_legende(f, k))
                if not os.path.exists(path):
                    ecrire_png(intro_pixels(d, o, w, h, cs), PALETTE_LEGENDE, path); n += 1
        if n:
            j.ok(f'{self.titre}: {n} image(s) created in {self.dossier}')
        self._exporter_durees(rom, projet, j)

    # ---- display time of each image (groups of the header, +4) ----
    FICHIER_DUREES = 'legend_timing.json'

    @staticmethod
    def _groupes(d):
        """[(offset of the group in the file, [(image no., frames)])]: one group per fresco, each a list of
        (image no., duration in frames) ended by 0xFFFF."""
        t = struct.unpack('>I', d[4:8])[0] - M.RAM_BANQUE
        ptrs, i, first = [], t, None
        while first is None or i < first:
            p = struct.unpack('>I', d[i:i + 4])[0] - M.RAM_BANQUE
            ptrs.append(p)
            first = p if first is None else min(first, p)
            i += 4
        out = []
        for p in ptrs:
            seq, o = [], p
            while struct.unpack('>H', d[o:o + 2])[0] != 0xFFFF:
                seq.append(struct.unpack('>HH', d[o:o + 4]))
                o += 4
            out.append((p, seq))
        return out

    def _exporter_durees(self, rom, projet, j):
        path = os.path.join(projet, self.dossier, self.FICHIER_DUREES)
        if os.path.exists(path):
            return
        corps = []
        for f in FICHIERS_LEGENDE:
            lignes = []
            for _, seq in self._groupes(rom.original(f)):
                lignes.append('    {' + ', '.join(f'"{nom_legende(f, k)}": {fr}' for k, fr in seq) + '}')
            corps.append(f'  "{f.split("/")[-1]}": [\n' + ',\n'.join(lignes) + '\n  ]')
        note = ('Display time of each legend image, in frames (about 60 per second), one block per fresco. '
                'The images of a block must stay in this order. GENERATE writes the values and warns when the '
                'total of a block differs from the original game.')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write('{\n  "note": %s,\n%s\n}\n' % (json.dumps(note), ',\n'.join(corps)))
        j.ok(f'{self.titre}: {self.FICHIER_DUREES} created in {self.dossier} (display times, US values)')

    def _importer_durees(self, rom, projet, j):
        path = os.path.join(projet, self.dossier, self.FICHIER_DUREES)
        if not os.path.exists(path):
            return
        try:
            with open(path, encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError) as ex:
            j.erreur(f'{self.FICHIER_DUREES} unreadable ({ex})')
            return
        modifies = 0
        for f in FICHIERS_LEGENDE:
            nomf = f.split('/')[-1]
            orig = self._groupes(rom.original(f))
            groupes = data.get(nomf)
            if not isinstance(groupes, list) or len(groupes) != len(orig):
                j.erreur(f'{self.FICHIER_DUREES}: "{nomf}" must be a list of {len(orig)} blocks')
                continue
            for g, (p, seq) in enumerate(orig, 1):
                noms = [nom_legende(f, k) for k, _ in seq]
                vals = groupes[g - 1]
                if not isinstance(vals, dict) or list(vals) != noms:
                    j.erreur(f'{self.FICHIER_DUREES}: {nomf} block {g} must contain, in this order: ' + ', '.join(noms))
                    continue
                try:
                    frames = [int(vals[n]) for n in noms]
                    if any(not 1 <= v <= 0xFFFE for v in frames):
                        raise ValueError
                except (TypeError, ValueError):
                    j.erreur(f'{self.FICHIER_DUREES}: {nomf} block {g}: durations must be whole numbers of frames (1 to 65534)')
                    continue
                avant = [fr for _, fr in seq]
                if frames == avant:
                    continue
                rom.ecrire(f, p, b''.join(struct.pack('>HH', k, fr) for (k, _), fr in zip(seq, frames)), 'legend')
                modifies += 1
                to, tn = sum(avant), sum(frames)
                if tn != to:
                    j.attention(f'{nomf} block {g}: total {tn} frames instead of {to} in the game ({tn - to:+d}, '
                                f'{(tn - to) / 60:+.1f} s): the fresco may not be in step any more')
        if modifies:
            j.ok(f'{self.FICHIER_DUREES}: display times changed in {modifies} block(s)')

    def importer(self, rom, mem, projet, j):
        """The images of a file follow one another: their room is pooled. The modified images are
        recompressed, the others keep their original bytes, everything is laid out again from the
        first image (2-byte aligned) and the pointer table (+8) is rewritten."""
        dossier = os.path.join(projet, self.dossier)
        if not os.path.isdir(dossier):
            return
        self._importer_durees(rom, projet, j)
        nmod = 0
        for f in FICHIERS_LEGENDE:
            d = rom.original(f)
            table = table_legende(d)
            debut = min(o for _, o, _, _, _ in table)
            fin = max(o + 6 + c for _, o, _, _, c in table)
            fin += fin & 1
            blocs, modifies = [], []        # modifies: (index in blocs, name, path, original pixels, w, h, cs)
            for k, o, w, h, cs in table:
                nom = nom_legende(f, k)
                path = os.path.join(dossier, nom)
                bloc = d[o:o + 6 + cs]
                if os.path.exists(path):
                    orig = intro_pixels(d, o, w, h, cs)
                    try:
                        px = lire_png(path, PALETTE_LEGENDE, taille=(w * 8, h * 8), permis=INDICES_LEGENDE)
                    except ErreurImage as ex:
                        j.erreur(str(ex)); px = orig
                    if px != orig:
                        bloc = self._bloc(d, o, px, w, h)
                        modifies.append((len(blocs), nom, path, orig, w, h, cs))
                    effacer_reduit(path)
                blocs.append(bloc + bytes(len(bloc) & 1))
            if not modifies:
                continue
            # The room of a legend image is the room of its file: the images are laid out again one
            # after the other and the file may grow up to its reserved sectors on the disc (never
            # beyond the RAM slot of the banks). Only if the file still overflows are the modified
            # images adapted (automatic reduction, straight into the ROM).
            maxi = min(rom.disque.place_possible(f) * S.USER, M.TAILLE_BANQUE)
            total = sum(len(x) for x in blocs)
            if debut + total > maxi:
                def avec(pxs):
                    res = list(blocs)
                    for (i, _, _, _, w, h, _), px in zip(modifies, pxs):
                        res[i] = self._bloc(d, table[i][1], px, w, h)
                    return res
                # First simplify only the heaviest images (white only, no dark edge), one by one, until
                # the file fits: the others keep all their colors.
                pxs = [lire_png(m[2], PALETTE_LEGENDE, taille=(m[4] * 8, m[5] * 8), permis=INDICES_LEGENDE)
                       for m in modifies]
                simplifiees = []
                for k in sorted(range(len(modifies)), key=lambda k: -len(blocs[modifies[k][0]])):
                    if debut + sum(len(x) for x in avec(pxs)) <= maxi:
                        break
                    m = modifies[k]
                    r = Reduction(PALETTE_LEGENDE, [_ouvrir(m[2], None, (m[4] * 8, m[5] * 8))],
                                  set(INDICES_LEGENDE))
                    pxs[k] = r.pixels(len(r.etapes) - 1)[0]
                    simplifiees.append(m[1])
                if debut + sum(len(x) for x in avec(pxs)) <= maxi:
                    red = pxs
                    j.info(f'{noms_courts(sorted(simplifiees))}: simplified to white only (no dark edge) to fit the room '
                           f'of the file; the other legend images keep all their colors')
                else:
                    red = reduire([m[2] for m in modifies], PALETTE_LEGENDE,
                                  lambda pxs: debut + sum(len(x) for x in avec(pxs)) <= maxi, j,
                                  [[list(INDICES_LEGENDE)]] * len(modifies), taille=None)
                if red is None:
                    j.erreur(f'{f.split("/")[-1]}: the legend images take {octets(total)} bytes once compressed, for '
                             f'{octets(maxi - debut)} of room, even when reducing the colors.')
                    continue
                blocs = avec(red)
                total = sum(len(x) for x in blocs)
            if debut + total > fin:
                fin = debut + total
                rom.agrandir(f, fin)
                j.info(f'{f.split("/")[-1]}: file enlarged to {octets(fin)} bytes '
                       f'({octets(len(d))} originally, {octets(maxi)} at most)')
                if fin > rom.disque.place_reservee(f) * S.USER:
                    j.info(f'{f.split("/")[-1]}: no longer fits in its sectors: moved to the free end of the data track '
                           f'(directory entry updated; to check in game)')
            donnees, ptrs, pos = bytearray(), [], debut
            for x in blocs:
                ptrs.append(M.RAM_BANQUE + pos); donnees += x; pos += len(x)
            donnees += bytes(fin - debut - len(donnees))
            t = struct.unpack('>I', d[8:12])[0] - M.RAM_BANQUE
            rom.ecrire(f, debut, bytes(donnees), 'legend')
            rom.ecrire(f, t, struct.pack('>%dI' % len(ptrs), *ptrs), 'legend')
            if len(modifies) > 3:
                j.ok(f'{noms_courts(m[1] for m in modifies)}: modified')
            else:
                for i, nom, _, _, _, _, cs in modifies:
                    n = struct.unpack('>H', blocs[i][4:6])[0]
                    j.ok(f'{nom}: modified ({octets(n)} compressed bytes, {octets(cs)} originally)')
            j.info(f'{f.split("/")[-1]}: {octets(total)} bytes used out of {octets(fin - debut)}')
            nmod += len(modifies)
        if not nmod:
            j.info('no image modified')


# ============================================================================
# Notebook (PROGRAM.004)
# ============================================================================
# The notebook opened with X (pages JACK / ITEM / EQUIP. / STATUS / OPTION) is drawn with 4 bits/pixel
# 8x8 tiles stored in [16-bit compressed size][LZSS] blocks of PROGRAM.004:
#   - 0x226EC (pointer in the code at 0x1A30): 629 tiles sent to VDP2 when the game starts (frame of the
#     notebook, tabs, DATA, page titles with their icon). The page titles are 12 x 3 tiles, the tabs
#     2 x 4 tiles, DATA 4 x 2 tiles, all stored column by column;
#   - 0x20A58 (pointer at 0xACAC): JACK page list (HP, HINT, LEVEL UP, OPTION and their "pts" boxes),
#     10 x 12 tiles, column by column, drawn by 0x2A1F90 when the page opens;
#   - 0x208D4 (no pointer found, rewritten in place): copy of the JACK title (tiles 0-32), kept in step.
# The OPTION page panels (MESSAGE, SOUND, WINDOW and their choices) are entries 59-69 of the fight table
# (TABLE_COMBAT, 12 x 2 tiles row by row): class CarnetOptions below.
# HP / B-HP / POINT / PTS of the bottom bar are not images: the game plots them pixel by pixel
# (0x2A28B8, data near 0x16424), they are not exported.
PAL_CARNET_TITRES = 0x24156          # palette 5 of the notebook (page titles)
PAL_CARNET = 0x24136                 # palette 4 (frame, tabs, DATA, JACK list); 13-14 are changed in game
PAL_CARNET_OPTIONS = 0x24176         # palette 8 (OPTION panels)


class CarnetBloc:
    """[16-bit compressed size][LZSS] block of PROGRAM.004, rewritten in place (its room = original size)."""

    def __init__(self, offset, pointeur=None):
        self._offset, self._pointeur = offset, pointeur

    @property
    def offset(self):
        return M.ici(M.P004, self._offset)

    @property
    def pointeur(self):
        return None if self._pointeur is None else M.ici(M.P004, self._pointeur)

    def lire(self, d):
        if self.pointeur is not None and \
                struct.unpack('>I', d[self.pointeur:self.pointeur + 4])[0] != M.RAM_P004 + self.offset:
            raise ErreurImage(f'PROGRAM.004: unexpected pointer at {self.pointeur:#x} (notebook)')
        cs = struct.unpack('>H', d[self.offset:self.offset + 2])[0]
        return S.lzss_decompress(d[self.offset + 2:self.offset + 2 + cs]), cs

    def place(self, d):
        cs = struct.unpack('>H', d[self.offset:self.offset + 2])[0]
        return (2 + cs + 1) & ~1           # up to the next even address (the next data is aligned)


class Carnet:
    """Notebook images. Each PNG = parts (block, 1st tile, width, height in tiles, x in the PNG),
    tiles stored column by column. copies: (block, 1st tile, number, source block, source 1st tile):
    tiles copied from another block after the import (JACK title of 0x208D4)."""
    dossier = 'notebook'
    titre = 'Notebook'
    BLOCS = {'vdp2': CarnetBloc(0x226EC, 0x1A30), 'jack': CarnetBloc(0x20A58, 0xACAC),
             'titre_jack': CarnetBloc(0x208D4)}
    COPIES = [('titre_jack', 0, 33, 'vdp2', 0x179)]

    def __init__(self, entrees):
        self.entrees = entrees          # [(PNG name, palette address, [(block, tile, w, h, x)])]

    @staticmethod
    def _taille(parts):
        return (max(x + w * 8 for _, _, w, _, x in parts), max(h * 8 for _, _, _, h, _ in parts))

    @staticmethod
    def _extraire(raws, parts, W, H):
        px = [[0] * W for _ in range(H)]
        for b, t0, w, h, x0 in parts:
            r = raws[b]
            for c in range(w):
                for l in range(h):
                    t = t0 + c * h + l
                    tp = tuile_vers_pixels(r[t * 32:t * 32 + 32], 4)
                    for y in range(8):
                        px[l * 8 + y][x0 + c * 8:x0 + c * 8 + 8] = tp[y]
        return px

    @staticmethod
    def _poser(raws, parts, px):
        for b, t0, w, h, x0 in parts:
            for c in range(w):
                for l in range(h):
                    t = t0 + c * h + l
                    raws[b][t * 32:t * 32 + 32] = pixels_vers_tuile(px, l, x0 // 8 + c, 4)

    def exporter(self, rom, projet, j):
        d = rom.original(M.P004)
        raws = {k: b.lire(d)[0] for k, b in self.BLOCS.items()}
        os.makedirs(os.path.join(projet, self.dossier), exist_ok=True)
        n = 0
        for nom, adr, parts in self.entrees:
            path = os.path.join(projet, self.dossier, nom)
            if not os.path.exists(path):
                W, H = self._taille(parts)
                ecrire_png(self._extraire(raws, parts, W, H), palette_unique(palette_rgb15(d, M.ici(M.P004, adr), 16)), path)
                n += 1
        if n:
            j.ok(f'{self.titre}: {n} image(s) created in {self.dossier}')

    def importer(self, rom, mem, projet, j):
        dossier = os.path.join(projet, self.dossier)
        if not os.path.isdir(dossier):
            return
        d = rom.original(M.P004)
        try:
            lus = {k: b.lire(d) for k, b in self.BLOCS.items()}
        except ErreurImage as ex:
            j.erreur(str(ex)); return
        raws = {k: bytearray(r) for k, (r, _) in lus.items()}
        mods, erreur = [], False                     # [(path, parts, original pixels, palette, PNG pixels)]
        for nom, adr, parts in self.entrees:
            path = os.path.join(dossier, nom)
            if not os.path.exists(path):
                continue
            W, H = self._taille(parts)
            pal = palette_unique(palette_rgb15(d, M.ici(M.P004, adr), 16))
            orig = self._extraire(raws, parts, W, H)
            try:
                px = lire_png(path, pal, taille=(W, H))
            except ErreurImage as ex:
                j.erreur(str(ex)); erreur = True; continue
            if px != orig:
                mods.append((path, parts, orig, pal, px))
        if erreur or not mods:
            if not mods and not erreur:
                j.info('no image modified')
            return

        def compresser(pxs):
            r = {k: bytearray(v) for k, v in raws.items()}
            for (_, parts, _, _, _), px in zip(mods, pxs):
                self._poser(r, parts, px)
            for b, t0, n, src, s0 in self.COPIES:
                r[b][t0 * 32:(t0 + n) * 32] = r[src][s0 * 32:(s0 + n) * 32]
            return {k: S.lzss_compress(bytes(r[k])) for k in r if bytes(r[k]) != bytes(raws[k])}

        def tient(pxs):
            return all(2 + len(c) <= self.BLOCS[k].place(d) for k, c in compresser(pxs).items())
        pxs = [m[4] for m in mods]
        if tient(pxs):
            for m in mods:
                effacer_reduit(m[0])
        else:
            pxs = reduire([m[0] for m in mods], [m[3] for m in mods], tient, j, [m[2] for m in mods])
            if pxs is None:
                j.erreur(f'Notebook images too detailed for their room in PROGRAM.004, even when reducing the '
                         f'colors: {noms_courts(os.path.basename(m[0]) for m in mods)}. Simplify them.')
                return
        for k, c in compresser(pxs).items():
            b = self.BLOCS[k]
            place = b.place(d)
            rom.ecrire(M.P004, b.offset, struct.pack('>H', len(c)) + c + bytes(place - 2 - len(c)), 'notebook')
            mem.noter(f'P004 notebook {b.offset:#x}', 2 + len(c), place)
        for m in mods:
            j.ok(os.path.basename(m[0]))


class CarnetOptions(Combat):
    """OPTION page panels: entries 59-69 of the fight table (12 x 2 tiles, row by row). Their room ends
    with entry 69 (entry 70, the VS logo, and the bytes before it are not touched)."""
    dossier = 'notebook'
    titre = 'Notebook (OPTION page)'
    fin_table = 70

    @staticmethod
    def _palette(d, nom):
        return palette_unique(palette_rgb15(d, M.ici(M.P004, PAL_CARNET_OPTIONS), 16))


# ============================================================================
# Catalogue
# ============================================================================
TITRE = EcranTitre([
    BlocTitre(1, 0x6012628, (0x60727B0, 14),
              ['PRESS', 'START', 'BUTTON', 'NOW_LOADING', 'START_MENU', 'SOUND_TEST'],
              contraintes=[((0, 1, 2), 86, 'PRESS + START + BUTTON')],
              # entry 4 (former "© CLIMAX 1996", unused in the US version) = START of the START / SOUND TEST menu
              variante=VarianteMenu(4, 1, [(0x60119DE, 0x7108, 0x7120),     # add #8,r1 -> add #32,r1
                                           (0x6011A08, 0xE401, 0xE404)])),  # mov #1,r4 -> mov #4,r4
    BlocTitre(2, 0x601263C, (0x60727B0, 14), ['DISTRIBUTED_BY_SEGA', 'CLIMAX_1996']),
])

INTRO = Intro([
    ('intro_01_A_ROLE_PLAYING_FABLE.png', 'D_SAVIOR/PROGRAM.507', 0),
    ('intro_02_CLIMAX_PRESENTS.png', 'D_SAVIOR/PROGRAM.507', 1),
    ('intro_03_PROGRAM.png', 'D_SAVIOR/PROGRAM.507', 2),
    ('intro_04_WRITTEN.png', 'D_SAVIOR/PROGRAM.507', 3),
    ('intro_05_COMPOSED.png', 'D_SAVIOR/PROGRAM.507', 4),
    ('intro_06_ILLUSTRATED.png', 'D_SAVIOR/PROGRAM.507', 5),
    ('intro_07_PARALLEL_I.png', 'D_SAVIOR/PROGRAM.507', 6),
    ('intro_08_PARALLEL_II.png', 'D_SAVIOR/PROGRAM.508', 6),
    ('intro_09_PARALLEL_III.png', 'D_SAVIOR/PROGRAM.509', 6),
    ('intro_10_JAILERS_ISLAND_BILAN.png', 'D_SAVIOR/PROGRAM.507', 8),
    ('intro_11_JAILERS_ISLAND_GARIAN.png', 'D_SAVIOR/PROGRAM.508', 8),
    ('intro_12_DEADMANS_CASTLE.png', 'D_SAVIOR/PROGRAM.507', 9),
    ('intro_13_TBC_IN_PARALLEL_IV.png', 'D_SAVIOR/PROGRAM.509', 14),
])

COMBAT = Combat([
    ('fight_03_FIGHT.png', 71, 14),
    ('fight_04_FIGHT_1.png', 72, 4),
    ('fight_05_FIGHT_2.png', 73, 4),
    ('fight_06_FIGHT_3.png', 74, 4),
    ('fight_07_READY.png', 75, 16),
    ('fight_08_GO.png', 76, 10),
    ('fight_09_KO.png', 77, 10),
    ('fight_10_WKO.png', 78, 14),
    ('fight_11_CAPTURED.png', 81, 24),
    ('fight_01_WINNER.png', 79, 18),
    ('fight_02_RESULTS.png', 80, 12),     # COMBAT PAY, BONUS, CAPTURE, FINISH, SPECIAL, BHP, TOTAL, chiffres
])

GAMEOVER = GameOver()
MINIJEU = MiniJeuTitre()
NOMS_COMBAT = NomsCombat()
CAPTURE_CHANCE = CaptureChance()
LEGENDE = Legende()

def _onglet(t_gauche, t_droite):
    return [('vdp2', t_gauche, 2, 4, 0), ('vdp2', t_droite, 2, 4, 16)]


CARNET = Carnet([
    ('notebook_01_JACK.png', PAL_CARNET_TITRES, [('vdp2', 0x179, 12, 3, 0)]),
    ('notebook_02_ITEM.png', PAL_CARNET_TITRES, [('vdp2', 0x19D, 12, 3, 0)]),
    ('notebook_03_EQUIPMENT.png', PAL_CARNET_TITRES, [('vdp2', 0x1C1, 12, 3, 0)]),
    ('notebook_04_STATUS.png', PAL_CARNET_TITRES, [('vdp2', 0x1E5, 12, 3, 0)]),
    ('notebook_05_OPTION.png', PAL_CARNET_TITRES, [('vdp2', 0x209, 12, 3, 0)]),
    ('notebook_06_DATA.png', PAL_CARNET, [('vdp2', 0x10A, 4, 2, 0)]),
    # tabs: left half = tab on the left of the notebook, right half = tab on the right
    ('notebook_07_TAB_JACK.png', PAL_CARNET, _onglet(0x112, 0x132)),
    ('notebook_08_TAB_ITEM.png', PAL_CARNET, _onglet(0x11A, 0x13A)),
    ('notebook_09_TAB_EQUIP.png', PAL_CARNET, _onglet(0x122, 0x142)),
    ('notebook_10_TAB_STATUS.png', PAL_CARNET, _onglet(0x12A, 0x14A)),
    ('notebook_11_JACK_MENU.png', PAL_CARNET, [('jack', 0, 10, 12, 0)]),     # HP, HINT, LEVEL UP, OPTION
])

CARNET_OPTIONS = CarnetOptions([
    ('notebook_12_MESSAGE.png', 59, 12),
    ('notebook_13_MESSAGE_FAST.png', 60, 12),
    ('notebook_14_MESSAGE_MID.png', 61, 12),
    ('notebook_15_MESSAGE_SLOW.png', 62, 12),
    ('notebook_16_SOUND.png', 63, 12),
    ('notebook_17_SOUND_MONO.png', 64, 12),
    ('notebook_18_SOUND_STEREO.png', 65, 12),
    ('notebook_19_WINDOW.png', 66, 12),
    ('notebook_20_WINDOW_1.png', 67, 12),
    ('notebook_21_WINDOW_2.png', 68, 12),
    ('notebook_22_WINDOW_3.png', 69, 12),
])

FAMILLES = [TITRE, INTRO, LEGENDE, COMBAT, CAPTURE_CHANCE, GAMEOVER, MINIJEU, NOMS_COMBAT, CARNET,
            CARNET_OPTIONS]


def exporter(rom, projet, j):
    for fam in FAMILLES:
        fam.exporter(rom, projet, j)


def importer(rom, mem, projet, j):
    global _JOURNAL
    _JOURNAL = j
    _SIGNALEES.clear()
    try:
        for fam in FAMILLES:
            j.section(fam.titre)
            fam.importer(rom, mem, projet, j)
            resumer_ecarts(j)
    finally:
        _ECARTS.clear()
        _JOURNAL = None
