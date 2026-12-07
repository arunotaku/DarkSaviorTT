"""Fonts: a single PNG engine for all the fonts of the game, described in POLICES (at the bottom).

Each font is exported as a sheet of 16 cells per row, 1 image pixel = 1 game pixel (like every
other PNG of the project). The background is really transparent; the dark blue zone to the right
of a glyph sets its width (advance); the cells of accented letters are pre-filled with their base
letter. The FONTS tab of the
interface shows the sheet with the codes and letters (no extra image in the project).

What varies from one font to another is described by:
  - glyph storage: 1 bit / pixel by rows, 4 bits by columns, 4 bits by rows,
    directly in the file or in an LZSS-compressed block (placed by the memoire module);
  - width storage: one byte per code, or a 32-bit word indexed by (code & 0x7F);
  - colors: binary (white / black), indexed palette, or gray levels;
  - reading rules inherited from previous versions (old PNG formats accepted).
"""
import os
import struct

from . import memoire as M
from . import socle as S

MARQUEUR = (20, 20, 70)              # zone beyond the width (dark blue, opaque)
SEUIL_ALPHA = 128                    # alpha below this = transparent = background (value 0)
COLS, GAP = 16, 1                    # cells per row; transparent gap between two cells
FOND = (90, 90, 90)                  # guide image
LABEL, PAD = 18, 6
JAUNE, GRIS_ETIQ = (255, 220, 0), (200, 200, 200)


# ---------------------------------------------------------------------------- glyph storage
class Lignes1bpp:
    """1 byte per row (8 pixels, most significant bit on the left)."""
    def taille(self, lg, ht): return ht

    def lire(self, b, lg, ht):
        return [[(b[y] >> (7 - x)) & 1 for x in range(lg)] for y in range(ht)]

    def ecrire(self, px, lg, ht):
        return bytes(sum(px[y][x] << (7 - x) for x in range(lg)) for y in range(ht))


class Colonnes4bpp:
    """4 bits per pixel, column by column (a whole column, then the next), high nibble first."""
    def taille(self, lg, ht): return lg * ht // 2

    def lire(self, b, lg, ht):
        nib = []
        for v in b:
            nib += [v >> 4, v & 15]
        return [[nib[x * ht + y] for x in range(lg)] for y in range(ht)]

    def ecrire(self, px, lg, ht):
        flat = [px[y][x] for x in range(lg) for y in range(ht)]
        return bytes(flat[i] << 4 | flat[i + 1] for i in range(0, len(flat), 2))


class Lignes4bpp:
    """4 bits per pixel, row by row, high nibble = left pixel."""
    def taille(self, lg, ht): return lg * ht // 2

    def lire(self, b, lg, ht):
        return [[(b[y * (lg // 2) + x // 2] >> (4 * (1 - x % 2))) & 15 for x in range(lg)] for y in range(ht)]

    def ecrire(self, px, lg, ht):
        return bytes((px[y][x] << 4) | px[y][x + 1] for y in range(ht) for x in range(0, lg, 2))


class Adresse:
    """Position of the US disc, given on the disc being processed (memoire.ici); fichier set by Police."""
    fichier = None

    @property
    def offset(self):
        return M.ici(self.fichier, self._offset) if self.fichier else self._offset


class Direct(Adresse):
    """Glyphs at a fixed position of the file."""
    def __init__(self, offset):
        self._offset = offset

    def charger(self, data):
        return bytearray(data[self.offset:]), self.offset

    def bloc(self, police, glyphes):
        return None


class Compresse:
    """Glyphs in an LZSS block (32-bit size apart); rewritten into a zone of the memoire module."""
    def __init__(self, zone, champ_taille):
        self.zone, self.champ_taille = zone, champ_taille

    def charger(self, data):
        z = M.zone_du_jeu(self.zone)
        size = struct.unpack('>I', data[self.champ_taille:self.champ_taille + 4])[0]
        return bytearray(S.lzss_decompress(data[z.debut:z.debut + size])), None


# ---------------------------------------------------------------------------- largeurs
class LargeursOctets(Adresse):
    def __init__(self, offset): self._offset = offset
    def pos(self, police, code): return self.offset + code - police.premier
    def lire(self, data, police, code): return data[self.pos(police, code)]
    def ecrire(self, data, police, code, w): data[self.pos(police, code)] = w
    def plage(self, police): return self.offset, self.offset + police.nombre


class LargeursMots32(Adresse):
    """32-bit word indexed by (code & 0x7F)."""
    def __init__(self, offset): self._offset = offset
    def pos(self, police, code): return self.offset + 4 * (code & 0x7F)
    def lire(self, data, police, code): return struct.unpack('>I', data[self.pos(police, code):self.pos(police, code) + 4])[0]
    def ecrire(self, data, police, code, w): struct.pack_into('>I', data, self.pos(police, code), w)
    def plage(self, police): return self.offset, self.offset + 4 * 128


# ---------------------------------------------------------------------------- colors
def _dist(a, b):
    return sum(abs(x - y) for x, y in zip(a, b))


class Binaire:
    def couleur(self, v): return (255, 255, 255) if v else (0, 0, 0)

    def lire(self, c):
        r, g, b = c
        if (r + g + b) / 3 > 160:
            return 1
        return None if b > r + 30 else 0


class Palette:
    def __init__(self, couleurs, legende=()):
        self.couleurs, self.legende = couleurs, legende

    def couleur(self, v): return self.couleurs[v]

    def lire(self, c):
        if _dist(c, MARQUEUR) < 30:
            return None
        return min(range(len(self.couleurs)), key=lambda k: _dist(self.couleurs[k], c))


class Gris:
    def couleur(self, v): return (v * 17,) * 3

    def lire(self, c):
        if _dist(c, MARQUEUR) < 30:
            return None
        return min(15, max(0, round(sum(c) / 3 / 17)))


# ---------------------------------------------------------------------------- description of a font
class ErreurPolice(Exception):
    pass


class Police:
    """Declarative description of a font (see POLICES)."""

    def __init__(self, png, fichier, titre, premier, nombre, largeur, hauteur, echelle, codage, stockage,
                 largeurs, couleurs, accents, marge=0, sep_largeur=' ', montre_caractere=False,
                 sans_marqueur='pleine', accent_largeur_base=False, legende=None, noms_ascii=False):
        self.png, self.fichier, self.titre = png, fichier, titre
        self.premier, self.nombre, self.lg, self.ht, self.s = premier, nombre, largeur, hauteur, echelle
        self.codage, self.stockage, self.largeurs, self.couleurs = codage, stockage, largeurs, couleurs
        for adr in (stockage, largeurs):
            if isinstance(adr, Adresse):
                adr.fichier = fichier
        self.accents = accents                    # {code: (lettre, lettre de base)}
        self.marge = marge                        # marker from column width + margin
        self.sep_largeur, self.montre_caractere = sep_largeur, montre_caractere
        self.sans_marqueur = sans_marqueur        # 'pleine' (full width) or 'inchangee' (unchanged)
        self.accent_largeur_base = accent_largeur_base
        self.legende = legende                    # [(value or -1 for the marker, label)] (FONTS tab legend)
        self.noms_ascii = noms_ascii              # labels without a Unicode font: "e acute"
        self.cw, self.ch = largeur + GAP, hauteur + GAP                  # cell pitch in the sheet (1:1)
        self.gcw = largeur * echelle + PAD                                # cell pitch in the guide image
        self.gch = hauteur * echelle + LABEL + PAD
        self.lignes = (nombre + COLS - 1) // COLS
        self.octets_glyphe = codage.taille(largeur, hauteur)

    def origine(self, i):
        r, c = divmod(i, COLS)
        return c * self.cw, r * self.ch

    def taille_png(self):
        return COLS * self.cw, self.lignes * self.ch

    def origine_guide(self, i):
        r, c = divmod(i, COLS)
        return c * self.gcw + PAD // 2, r * self.gch + LABEL

    def taille_guide(self):
        return COLS * self.gcw, self.lignes * self.gch + (40 if self.legende else 0)

    def glyphe(self, g, code):
        o = (code - self.premier) * self.octets_glyphe
        return self.codage.lire(g[o:o + self.octets_glyphe], self.lg, self.ht)

    def poser(self, g, code, px):
        o = (code - self.premier) * self.octets_glyphe
        g[o:o + self.octets_glyphe] = self.codage.ecrire(px, self.lg, self.ht)

    def marqueur(self, v, x, w):
        return v == 0 and x >= w + self.marge


# ---------------------------------------------------------------------------- sheet (1 image pixel = 1 game pixel)
def _couleur(pol, v, marque):
    """RGBA of a pixel of the sheet: value 0 (background) is really transparent."""
    if marque:
        return MARQUEUR + (255,)
    return (0, 0, 0, 0) if v == 0 else tuple(pol.couleurs.couleur(v)) + (255,)


def _pixel(pol, c):
    """RGBA pixel of the sheet -> value (transparent = 0), or None for the zone beyond the width."""
    return 0 if c[3] < SEUIL_ALPHA else pol.couleurs.lire(c[:3])


def _ecrire_case(pix, pol, i, px, w):
    x0, y0 = pol.origine(i)
    for y in range(pol.ht):
        for x in range(pol.lg):
            v = px[y][x]
            pix[x0 + x, y0 + y] = _couleur(pol, v, pol.marqueur(v, x, w))


def ouvrir_feuille(pol, path):
    """RGBA sheet; refuses any other size (a zoomed sheet in particular)."""
    from PIL import Image
    im = Image.open(path)
    im.load()
    if im.size != pol.taille_png():
        W, H = im.size
        if im.size == pol.taille_guide():
            raise ErreurPolice(f'{pol.png}: this is the old zoomed format. Run EXTRACT: it converts the sheet '
                               f'to 1 image pixel = 1 game pixel (the old file is kept).')
        raise ErreurPolice(f'{pol.png}: {W}x{H} pixels instead of {pol.taille_png()[0]}x{pol.taille_png()[1]}: '
                           f'1 image pixel = 1 game pixel, keep the dimensions of the exported sheet')
    return im.convert('RGBA')


def lire_grille(pol, im):
    """{cell index: rows of values} of an RGBA sheet; None = zone beyond the width (width marker)."""
    pix = im.load()
    out = {}
    for i in range(pol.nombre):
        x0, y0 = pol.origine(i)
        out[i] = [[_pixel(pol, pix[x0 + x, y0 + y]) for x in range(pol.lg)] for y in range(pol.ht)]
    return out


def _largeur_marquee(pol, c):
    """(pixels without markers, width) of a cell read with lire_grille; width None if there is no marker."""
    px = [[0 if v is None else v for v in row] for row in c]
    marques = [x for x in range(pol.lg) if any(c[y][x] is None for y in range(pol.ht))]
    return px, (marques[0] - pol.marge if marques else None)


# ---------------------------------------------------------------------------- export
def _contenu(pol, data, g, code):
    """(pixels, width) of a cell, accents pre-filled with the base letter."""
    base = pol.accents[code][1] if code in pol.accents else ''
    if base:
        return pol.glyphe(g, S.BASE_CODE.get(base, ord(base))), pol.largeurs.lire(data, pol, S.BASE_CODE.get(base, ord(base)))
    return pol.glyphe(g, code), pol.largeurs.lire(data, pol, code)


def exporter_png(pol, data, path):
    from PIL import Image
    g, _ = pol.stockage.charger(data)
    im = Image.new('RGBA', pol.taille_png(), (0, 0, 0, 0))
    pix = im.load()
    for i in range(pol.nombre):
        px, w = _contenu(pol, data, g, pol.premier + i)
        _ecrire_case(pix, pol, i, px, w)
    im.save(path, optimize=True)


def convertir_ancien(pol, data, path):
    """Old sheet (each game pixel drawn as a square, labels, grey background) -> 1:1 sheet with a real
    transparency. The old file is kept next to it (_old_zoom.png). Returns True if converted.
    A very old sheet without any width marker keeps the widths of the game (as GENERATE used to do)."""
    from PIL import Image
    try:
        im = Image.open(path).convert('RGB')
    except OSError:
        return False
    if im.size != pol.taille_guide():
        return False
    pix, S_ = im.load(), pol.s
    cases = {}
    for i in range(pol.nombre):
        x0, y0 = pol.origine_guide(i)
        cases[i] = [[pol.couleurs.lire(pix[x0 + x * S_ + S_ // 2, y0 + y * S_ + S_ // 2])
                     for x in range(pol.lg)] for y in range(pol.ht)]
    sans_marqueur = all(v is not None for c in cases.values() for row in c for v in row)
    g, _ = pol.stockage.charger(data)
    new = Image.new('RGBA', pol.taille_png(), (0, 0, 0, 0))
    npix = new.load()
    for i, c in cases.items():
        code = pol.premier + i
        px, w = _largeur_marquee(pol, c)
        if sans_marqueur:
            base = pol.accents.get(code, (None, None))[1]
            w = (pol.largeurs.lire(data, pol, S.BASE_CODE.get(base, ord(base))) if base and px != pol.glyphe(g, code)
                 else pol.largeurs.lire(data, pol, code))
        elif w is None:
            w = pol.lg
        nx, ny = pol.origine(i)
        for y in range(pol.ht):
            for x in range(pol.lg):
                v = px[y][x]
                npix[nx + x, ny + y] = _couleur(pol, v, pol.marqueur(v, x, w))
    os.replace(path, path[:-4] + '_old_zoom.png')
    new.save(path, optimize=True)
    return True


def completer_png(pol, data, path):
    """Existing sheet: pre-fills the accent cells still identical to the original game
    (new accent added to the tool). Cells already drawn are never touched."""
    try:
        im = ouvrir_feuille(pol, path)
    except (ErreurPolice, OSError):
        return []
    g, _ = pol.stockage.charger(data)
    grille, pix, faits = lire_grille(pol, im), im.load(), []
    for code in sorted(pol.accents):
        i = code - pol.premier
        px, w = _largeur_marquee(pol, grille[i])
        w = pol.lg if w is None else w
        if px != pol.glyphe(g, code) or w != pol.largeurs.lire(data, pol, code):
            continue
        _ecrire_case(pix, pol, i, *_contenu(pol, data, g, code))
        faits.append(code)
    if faits:
        im.save(path, optimize=True)
    return faits


# ---------------------------------------------------------------------------- import
def importer_png(pol, data, g, path):
    """Reads the sheet again; modifies data (widths, direct glyphs) and g (glyphs). Returns the modified codes."""
    cases = lire_grille(pol, ouvrir_feuille(pol, path))
    L = pol.largeurs
    modifies = []
    for i, c in cases.items():
        code = pol.premier + i
        px, w = _largeur_marquee(pol, c)
        mod = px != pol.glyphe(g, code)
        if mod:
            pol.poser(g, code, px)
        cur = L.lire(data, pol, code)
        base = pol.accents.get(code, (None, None))[1]
        if w is None:
            w = pol.lg if pol.sans_marqueur == 'pleine' else cur
        if pol.accent_largeur_base and mod and base and w == cur:
            w = L.lire(data, pol, S.BASE_CODE.get(base, ord(base)))     # letter drawn without touching the blue zone
        if w != cur:
            L.ecrire(data, pol, code, w); mod = True
        if mod:
            modifies.append(code)
    return modifies


# ---------------------------------------------------------------------------- catalogue
ACCENTS = {0x5B: ('é', 'e'), 0x5C: ('è', 'e'), 0x5D: ('ê', 'e'), 0x5E: ('ë', 'e'), 0x5F: ('à', 'a'),
           0x60: ('ç', 'c')}
ACCENTS_U = {**ACCENTS, 0x7B: ('ô', 'o'), 0x7C: ('ù', 'u'), 0x7D: ('î', 'i'), 0x7E: ('û', 'u')}     # PROGRAM.004 fonts only
ACCENTS_SCRIPT = {**ACCENTS_U, 0x40: ('â', 'a')}     # dialogue font only
_NOMS_ASCII = {'é': 'e acute', 'è': 'e grave', 'ê': 'e circ', 'ë': 'e diaer', 'à': 'a grave', 'ç': 'c cedil',
               'û': 'u circ', 'ù': 'u grave', 'ô': 'o circ', 'î': 'i circ', 'â': 'a circ'}

PALETTE_SAUVEGARDES = [(0, 0, 0), (70, 70, 70), (255, 255, 255), (220, 200, 0), (150, 150, 150),
                       (90, 90, 200), (200, 90, 90), (90, 200, 90), (0, 200, 200), (200, 0, 200),
                       (120, 60, 0), (0, 120, 60), (60, 0, 120), (250, 150, 50), (50, 150, 250),
                       (150, 250, 50)]

# End credits (PROGRAM.505): approximate colors read on a screenshot (the palette is not in the file):
# dark green at the top of the letters (9), pale green at the bottom (1), 10-13 smoothing, 14 outline.
PALETTE_GENERIQUE = [(0, 0, 0), (200, 248, 200), (176, 232, 176), (120, 190, 120), (160, 220, 160),
                     (144, 210, 144), (88, 150, 88), (136, 200, 136), (72, 132, 72), (56, 112, 56),
                     (96, 150, 120), (110, 170, 130), (124, 182, 140), (140, 196, 150), (16, 24, 16),
                     (240, 240, 240)]

POLICES = [
    # Dialogues, PROGRAM.004 (RAM descriptor 0x2A7788): 8x15, 1 bit/pixel, codes 0x21..0x83
    Police('fonts_script.png', M.P004, 'Dialogs', 0x21, 99, 8, 15, 8, Lignes1bpp(), Direct(0x15C8A),
           LargeursOctets(0x15C8A + 99 * 15), Binaire(), ACCENTS_SCRIPT, sep_largeur='  ',
           accent_largeur_base=True, noms_ascii=True),
    # Small 8x12 font of the {0D} messages (Snakebird menu...), RAM descriptor 0x2A779C
    Police('fonts_menus.png', M.P004, 'Notebook', 0x21, 94, 8, 12, 8, Lignes1bpp(), Direct(0x157C4),
           LargeursOctets(0x157C4 + 94 * 12), Binaire(), ACCENTS_U, sep_largeur='  ',
           accent_largeur_base=True, noms_ascii=True),
    # Main menu / saves, PROGRAM.506 (RAM 0x06052730): 12x16 pre-shaded, 4 bits/pixel
    # by columns; 0 = background, 2 = stroke, 4 = smoothing; 0x7F..0x83 = Roman numerals I..V
    Police('fonts_saves.png', 'D_SAVIOR/PROGRAM.506', 'Main Menu', 0x21, 99, 12, 16, 6, Colonnes4bpp(),
           Direct(0x22730), LargeursOctets(0x22730 + 99 * 96), Palette(PALETTE_SAUVEGARDES), ACCENTS,
           legende=[(0, 'background'), (2, 'stroke'), (4, 'smoothing'), (5, 'shade'), (3, 'shade'),
                    (-1, 'beyond width')]),
    # Sound Test, PROGRAM.439: 128 glyphs 16x16 in gray levels, compressed (LZSS);
    # on-screen advance = 2 x width + 2; widths in 32-bit words indexed by (code & 0x7F)
    Police('fonts_soundtest.png', 'D_SAVIOR/PROGRAM.439', 'Sound Test', 0x20, 0x80, 16, 16, 4, Lignes4bpp(),
           Compresse('439 font', 0xD6D8), LargeursMots32(0x2B52C), Gris(), ACCENTS, marge=1,
           montre_caractere=True, sans_marqueur='inchangee'),
    # End credits, PROGRAM.505 (RAM 0x06090000): codes 0x07..0x103 = glyphs 0..252, 24x24, 4 bits/pixel
    # by columns, at 0xB710; one width byte per code at 0x1D4C9 + code (on-screen advance = width - 2).
    # Three alphabets (large 07-4E, small italic 6F-BD, medium BE-104) and kana (4F-6E). Code 0x104
    # (medium "-") overlaps the width table: not in the sheet. No accent slot (no unused cell).
    Police('fonts_credits.png', 'D_SAVIOR/PROGRAM.505', 'End Credits', 0x07, 0xFD, 24, 24, 3, Colonnes4bpp(),
           Direct(0xB710), LargeursOctets(0x1D4D0), Palette(PALETTE_GENERIQUE), {}, sans_marqueur='inchangee',
           legende=[(0, 'background'), (9, 'top'), (3, 'middle'), (1, 'bottom'), (12, 'smoothing'),
                    (14, 'outline'), (-1, 'beyond width')]),
]
POLICE_GENERIQUE = POLICES[-1]


# ---------------------------------------------------------------------------- steps
def exporter(rom, projet, j):
    for pol in POLICES:
        path = os.path.join(projet, pol.png)
        data = rom.original(pol.fichier)
        lettres = ' '.join(pol.accents[c][0] for c in sorted(pol.accents))
        if os.path.exists(path) and convertir_ancien(pol, data, path):
            j.ok(f'{pol.png}: converted to 1 image pixel = 1 game pixel with a transparent background '
                 f'(old file kept as {pol.png[:-4]}_old_zoom.png)')
        if not os.path.exists(path):
            exporter_png(pol, data, path)
            j.ok(f'{pol.png} created ({pol.titre} font' + (f'; {lettres} pre-filled, to be drawn)' if lettres else ')'))
        else:
            faits = completer_png(pol, data, path)
            if faits:
                j.ok(f'{pol.png}: cell(s) ' + ', '.join('%02X (%s)' % (c, pol.accents[c][0]) for c in faits)
                     + ' prepared with the base letter, to be redrawn')


def importer(rom, mem, projet, j):
    """Puts the PNGs present back into the game. Returns the list of the fonts present."""
    presentes = []
    for pol in POLICES:
        path = os.path.join(projet, pol.png)
        if not os.path.exists(path):
            continue
        presentes.append(pol.png)
        data = bytearray(rom.lire(pol.fichier))
        g, debut = pol.stockage.charger(data)
        try:
            mods = importer_png(pol, data, g, path)
        except ErreurPolice as ex:
            j.erreur(str(ex)); continue
        except OSError as ex:
            j.erreur(f'{pol.png}: unreadable image ({ex})'); continue
        j.ok(f'{pol.png}: {len(mods)} glyph(s) modified' + (': ' + ' '.join('%02X' % c for c in mods) if mods else ''))
        if not mods:
            continue
        a, b = pol.largeurs.plage(pol)
        rom.ecrire(pol.fichier, a, data[a:b], pol.png)
        if debut is not None:
            n = pol.nombre * pol.octets_glyphe
            rom.ecrire(pol.fichier, debut, g[:n], pol.png)
        else:
            st = pol.stockage
            comp = S.lzss_compress(bytes(g))

            def taille(ram, rom_, st=st, n=len(comp), f=pol.fichier, nom=pol.png):
                rom_.ecrire(f, st.champ_taille, struct.pack('>I', n), nom)
            mem.demander(M.Bloc(pol.png, comp, [st.zone], apres=taille,
                                conseil='Glyphs too crowded for the original space: simplify the drawings.'))
    return presentes
