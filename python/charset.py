"""Character slots: which letter each reassignable code of the game fonts stands for.

The game has no accents: a new letter takes the place of a symbol the game never displays
(15 slots, see SLOTS). ASSETS\\charset.json lists, for each slot, the letter it stands for, the
base letter its cell is pre-filled with, and the fonts that have it. Without the file, the French
set is used (and the file is created). Editing it is all that is needed to add a letter
(for example the Spanish "¿" in slot 2E): run EXTRACT, draw the cell, GENERATE.
"""
import json
import os
import unicodedata

from . import polices as PO
from . import socle as S
from . import textes as T
from .projet import Erreur

FICHIER = 'charset.json'
FONTS = {'fonts_script.png': 'script', 'fonts_menus.png': 'menus',
         'fonts_saves.png': 'saves', 'fonts_soundtest.png': 'soundtest'}
TOUTES = ['script', 'menus', 'saves', 'soundtest']

# code -> symbol the game itself would show (never used in the game text, except where noted)
ORIGINAL = {0x2E: '$', 0x30: '&', 0x3C: '<', 0x3E: '>', 0x40: '@', 0x5B: '[', 0x5C: '\\', 0x5D: ']',
            0x5E: '^', 0x5F: '_', 0x60: '`', 0x7B: '{', 0x7C: '|', 0x7D: '}', 0x7E: '~'}
SLOTS = sorted(ORIGINAL)
# table of the original game (letter -> code), taken before any slot is reassigned: used for the base letters
BASE = {ch: c for c, ch in S.CHARS.items() if c not in ORIGINAL and ch != ' '}
BASE.update({ch: c for c, ch in ORIGINAL.items()})
S.BASE_CODE.update(BASE)
# slots that do not exist in some fonts (the game itself uses the code there)
INTERDIT = {0x3E: ['soundtest'],                     # the Sound Test shows ">>"
            0x40: ['menus', 'saves', 'soundtest'], 0x7B: ['saves', 'soundtest'], 0x7C: ['saves', 'soundtest'],
            0x7D: ['saves', 'soundtest'], 0x7E: ['saves', 'soundtest']}

DEFAUT = {0x5B: ('é', 'e'), 0x5C: ('è', 'e'), 0x5D: ('ê', 'e'), 0x5E: ('ë', 'e'), 0x5F: ('à', 'a'),
          0x60: ('ç', 'c'), 0x7B: ('ô', 'o'), 0x7C: ('ù', 'u'), 0x7D: ('î', 'i'), 0x7E: ('û', 'u'),
          0x40: ('â', 'a')}

NOTE = ("One entry per slot (code in hexadecimal). 'char': the letter typed in the JSON texts (empty = slot unused, "
        "the game symbol stays). 'base': letter whose drawing pre-fills the cell (optional). 'fonts': among "
        "script, menus, saves, soundtest. Slots not shown in a font cannot be drawn there. Never reuse a letter "
        "twice. After a change: EXTRACT FROM..., redraw the cell, GENERATE.")


def fonts_possibles(code):
    return [f for f in TOUTES if f not in INTERDIT.get(code, [])]


def defaut():
    return {c: {'char': DEFAUT.get(c, ('', ''))[0], 'base': DEFAUT.get(c, ('', ''))[1],
                'fonts': fonts_possibles(c)} for c in SLOTS}


def _base_auto(ch):
    for c in unicodedata.normalize('NFD', ch):
        if not unicodedata.combining(c) and c.isascii() and c.isalpha():
            return c
    return ''


def verifier(slots):
    """Returns the slots (cleaned) or raises Erreur."""
    out, vus = {}, {}
    for code in SLOTS:
        s = slots.get(code, {'char': '', 'base': '', 'fonts': fonts_possibles(code)})
        ch, base = s.get('char', ''), s.get('base', '')
        if base == '' and ch:
            base = _base_auto(ch)
        fonts = [f for f in s.get('fonts', fonts_possibles(code))]
        nom = '%02X' % code
        if len(ch) > 1 or ch in ('{', '}', '\n', ' '):
            raise Erreur(f'{FICHIER}: slot {nom}: "char" must be a single letter (not a space or brace).')
        if ch:
            if ch in vus:
                raise Erreur(f'{FICHIER}: the letter {ch!r} is used by slots {vus[ch]} and {nom}.')
            if ch in S.CHARS.values() and ch != ORIGINAL[code] and S.REV.get(ch) not in SLOTS:
                raise Erreur(f'{FICHIER}: slot {nom}: {ch!r} already exists in the game font.')
            vus[ch] = nom
        if base and base not in BASE:
            raise Erreur(f'{FICHIER}: slot {nom}: "base" must be one character of the original game font '
                         f'(letter, digit, punctuation).')
        for f in fonts:
            if f not in TOUTES:
                raise Erreur(f'{FICHIER}: slot {nom}: unknown font {f!r} (script, menus, saves, soundtest).')
        fonts = [f for f in fonts if f not in INTERDIT.get(code, [])]
        out[code] = {'char': ch, 'base': base, 'fonts': fonts}
    return out


def lire(projet):
    """Slots read from ASSETS\\charset.json (French defaults if the file is missing)."""
    path = os.path.join(projet, FICHIER)
    if not os.path.exists(path):
        return verifier(defaut())
    try:
        d = json.load(open(path, encoding='utf-8'))
        brut = {int(k, 16): v for k, v in d['slots'].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as ex:
        raise Erreur(f'{FICHIER} unreadable ({ex}). Delete it to get the default file again.')
    for c in brut:
        if c not in ORIGINAL:
            raise Erreur(f'{FICHIER}: code {c:02X} is not a reassignable slot. Allowed: '
                         + ' '.join('%02X' % x for x in SLOTS))
    return verifier(brut)


def ecrire(projet, slots):
    os.makedirs(projet, exist_ok=True)
    lignes = [json.dumps({'char': s['char'], 'base': s['base'], 'fonts': s['fonts']}, ensure_ascii=False)
              for c, s in sorted(slots.items())]
    corps = ',\n'.join('  "%02X": %s' % (c, l) for (c, _), l in zip(sorted(slots.items()), lignes))
    with open(os.path.join(projet, FICHIER), 'w', encoding='utf-8', newline='\n') as f:
        f.write('{\n "note": %s,\n "slots": {\n%s\n }\n}\n' % (json.dumps(NOTE), corps))


def appliquer(projet, journal=None):
    """Loads charset.json (creates it if the project folder exists) and updates the tables of the tool."""
    slots = lire(projet)
    if os.path.isdir(projet) and not os.path.exists(os.path.join(projet, FICHIER)):
        ecrire(projet, slots)
        if journal:
            journal.ok(f'{FICHIER} created (default set: French accents). Edit it to use other letters.')
    for code in SLOTS:
        S.CHARS[code] = slots[code]['char'] or ORIGINAL[code]
    S.REV.clear()
    S.REV.update({v: k for k, v in S.CHARS.items()})
    S.ACCENT_CODES.clear()
    S.ACCENT_CODES.update(c for c in SLOTS if slots[c]['char'])
    for pol in PO.POLICES:
        cle = FONTS.get(pol.png)
        if cle is None:                                     # end credits: own codes, no slot
            continue
        pol.accents = {c: (slots[c]['char'], slots[c]['base']) for c in SLOTS
                       if slots[c]['char'] and cle in slots[c]['fonts']}
    S.MP_REFUSES.clear()
    S.MP_REFUSES.update(slots[c]['char'] for c in SLOTS if slots[c]['char'] and 'saves' not in slots[c]['fonts'])
    T.ACCENTS_ST.clear()
    T.ACCENTS_ST.update({slots[c]['char']: c for c in SLOTS if slots[c]['char'] and 'soundtest' in slots[c]['fonts']})
    T.ACCENTS_ST_REV.clear()
    T.ACCENTS_ST_REV.update({v: k for k, v in T.ACCENTS_ST.items()})
    for c in SLOTS:                                         # hidden mini-game: no accents, base letter
        ch = slots[c]['char']
        if ch and unicodedata.normalize('NFD', ch)[0] == ch and slots[c]['base']:
            T._SANS_ACCENT[ch] = slots[c]['base']
    if journal:
        perso = [f"{slots[c]['char']} ({c:02X})" for c in SLOTS
                 if slots[c]['char'] != DEFAUT.get(c, ('',))[0]]
        if perso:
            journal.ok('charset.json: custom letters: ' + ', '.join(perso))
    return slots


# ============================================================================
# Cells of the font sheets (used by the FONTS tab of the interface)
# ============================================================================
def feuille(pol, projet):
    """RGBA sheet of a font (PIL image), or None if the file is missing. Raises Erreur if unusable."""
    path = os.path.join(projet, pol.png)
    if not os.path.exists(path):
        return None
    try:
        return PO.ouvrir_feuille(pol, path)
    except (PO.ErreurPolice, OSError) as ex:
        raise Erreur(str(ex))


def _enregistrer(pol, projet, im):
    im.save(os.path.join(projet, pol.png), optimize=True)


def case_de(pol, x, y):
    """Code of the cell under the pixel (x, y) of the sheet, or None (gap between cells, outside)."""
    c, r = x // pol.cw, y // pol.ch
    i = r * PO.COLS + c
    if c >= PO.COLS or not 0 <= i < pol.nombre or x % pol.cw >= pol.lg or y % pol.ch >= pol.ht:
        return None
    return pol.premier + i


def lire_case(pol, im, code):
    """(pixels, width) of one cell of the sheet."""
    px, w = PO._largeur_marquee(pol, PO.lire_grille(pol, im)[code - pol.premier])
    return px, (pol.lg if w is None else w)


def image_case(pol, im, code, zoom=1):
    """RGBA image of one cell (with its width marker), enlarged `zoom` times."""
    x0, y0 = pol.origine(code - pol.premier)
    c = im.crop((x0, y0, x0 + pol.lg, y0 + pol.ht))
    return c.resize((pol.lg * zoom, pol.ht * zoom), 0) if zoom > 1 else c


def assigner(projet, code, ch, base, fonts):
    """Changes a slot of charset.json (raises Erreur if invalid) and applies it."""
    slots = lire(projet)
    slots[code] = {'char': ch, 'base': base, 'fonts': fonts}
    slots = verifier(slots)
    ecrire(projet, slots)
    appliquer(projet)
    return slots


def exporter_case(pol, projet, code, dest):
    """Saves one cell as a PNG of the size of a glyph (1 image pixel = 1 game pixel), width marker included."""
    im = feuille(pol, projet)
    if im is None:
        raise Erreur(f'{pol.png} not found: run EXTRACT first.')
    image_case(pol, im, code).save(dest)


_ORIGINAUX = {}


def glyphe_original(pol, chemin_us1, code):
    """(pixels, width) of the glyph `code` of the ORIGINAL game font (read in the USA or Europe dump, cached)."""
    cle = (pol.png, chemin_us1)
    if cle not in _ORIGINAUX:
        from .socle import Disque
        from . import memoire as M
        try:
            disque = Disque(chemin_us1)
            data = disque.read_file(pol.fichier)
        except (OSError, KeyError, ValueError) as ex:
            raise Erreur(f'Original USA or Europe dump unreadable ({chemin_us1}): {ex}')
        M.choisir_famille(disque.famille())
        _ORIGINAUX[cle] = (data, pol.stockage.charger(data)[0])
    data, g = _ORIGINAUX[cle]
    return pol.glyphe(g, code), pol.largeurs.lire(data, pol, code)


def copier_case(pol, projet, base, code, chemin_us1):
    """Puts the glyph of the base letter, as drawn in the ORIGINAL game, into the cell `code` (whatever the
    cell contains now: an imported PNG, an earlier drawing...). Starting point for a new letter."""
    im = feuille(pol, projet)
    if im is None:
        raise Erreur(f'{pol.png} not found: run EXTRACT first.')
    c = BASE.get(base)
    if c is None or not pol.premier <= c < pol.premier + pol.nombre:
        raise Erreur(f'The base letter {base!r} does not exist in this font.')
    px, w = glyphe_original(pol, chemin_us1, c)
    PO._ecrire_case(im.load(), pol, code - pol.premier, px, w)
    _enregistrer(pol, projet, im)
    return w


def _largeur_png(pol, s):
    """Width of a glyph from its PNG `s` (RGBA, at most a cell). Rule, in this order:
    1. an opaque dark blue column (the marker of an exported cell) = the end of the glyph: width = its
       first column - margin;
    2. no marker and the image narrower than a cell: width = the real width of the image (pixels);
    3. otherwise (image as wide as a cell, no marker): right edge of the drawing + 2."""
    W, H = s.size
    pts = s.load()
    marques = [x for x in range(W) if any(pts[x, y][3] >= PO.SEUIL_ALPHA and PO._dist(pts[x, y][:3], PO.MARQUEUR) < 30
                                         for y in range(H))]
    if marques:
        return max(1, marques[0] - pol.marge)
    if W < pol.lg:
        return W
    cols = [x for x in range(W) for y in range(H)
            if pts[x, y][3] >= PO.SEUIL_ALPHA and (pol.couleurs.lire(pts[x, y][:3]) or 0)]
    return min(pol.lg, max(cols) + 2) if cols else max(1, pol.lg // 2)


def remplacer_case(pol, projet, code, src, largeur=None):
    """Draws the PNG `src` in the cell `code` of the sheet. The image is the size of a glyph or smaller
    (aligned top left): 1 image pixel = 1 game pixel. Transparent pixels are the background; colors are
    snapped to the colors of the font (light pixels = letter in the black-and-white fonts; a black letter on
    an opaque white background is inverted). The width is read from the PNG unless given (see _largeur_png)."""
    from PIL import Image
    im = feuille(pol, projet)
    if im is None:
        raise Erreur(f'{pol.png} not found: run EXTRACT first.')
    try:
        s = Image.open(src).convert('RGBA')
    except OSError as ex:
        raise Erreur(f'{src}: unreadable image ({ex})')
    if s.size[0] > pol.lg or s.size[1] > pol.ht:
        raise Erreur(f'{os.path.basename(src)}: {s.size[0]}x{s.size[1]} pixels, but a glyph of this font is at most '
                     f'{pol.lg}x{pol.ht} (1 image pixel = 1 game pixel).')
    toile = Image.new('RGBA', (pol.lg, pol.ht), (0, 0, 0, 0))
    toile.paste(s, (0, 0))
    pts = toile.load()
    tous = [(x, y) for y in range(pol.ht) for x in range(pol.lg)]
    opaques = [p for p in tous if pts[p][3] >= PO.SEUIL_ALPHA]
    inverser = False
    if isinstance(pol.couleurs, PO.Binaire) and len(opaques) == len(tous):
        clairs = sum(1 for p in opaques if sum(pts[p][:3]) / 3 > 160)
        inverser = clairs > 0.6 * len(opaques)
    px = [[0] * pol.lg for _ in range(pol.ht)]
    for (x, y) in opaques:
        r, g, b, _a = pts[x, y]
        if inverser:
            r, g, b = 255 - r, 255 - g, 255 - b
        px[y][x] = pol.couleurs.lire((r, g, b)) or 0
    if largeur is None:
        largeur = _largeur_png(pol, s)
    largeur = max(1, min(pol.lg, int(largeur)))
    PO._ecrire_case(im.load(), pol, code - pol.premier, px, largeur)
    _enregistrer(pol, projet, im)
    return largeur
