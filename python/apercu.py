"""Dialogue preview: draws a script message as it will appear in the dialogue box,
without starting the emulator or reading the ROM (used by the GUI previews).

Uses the dialogue font of the project (ASSETS\\fonts_script.png, with the accents drawn)
and the names of misc.json (translation, otherwise original).

Measurements taken on a screenshot of the game (Ymir, "Jack: Le capitaine dit vrai !"):
screen 320 x 240, first line at x = 20, following lines at x = 31, lines at y = 153 + 16 n,
4 lines per page, character advance = font width + 2, space = 7, arrow at
(264, 217). The widest English text of the game ends at x = 298: beyond LIMITE, the line
is flagged.

Script codes:
  \\n            next line
  {02}           wait for the button (arrow), then new page
  {07}           new page (no wait if it is not preceded by {02})
  {NOM:xx}       name no. xx of misc.json
  {09}{xx}       variable number (shown as "999")     {03} item name ("Objet")
  {10}           price ("9999")                        {13}{xx} pause    {14}{xx} effect
  {0D}           small 8x12 font (Snakebird menus: frame not checked)
  other codes    not displayed (listed under the image)
"""
import os
import re

from PIL import Image, ImageDraw

from . import polices as PO
from . import socle as S
from .projet import Erreur

# ---------------------------------------------------------------------------- box measurements
ECRAN = (320, 240)
X_PREMIERE, X_SUITE = 20, 31        # start of the 1st line of a page / of the following lines
Y0, INTERLIGNE, LIGNES_MAX = 153, 16, 4
ECART, ESPACE = 2, 7                # avance = largeur + ECART ; largeur de l'espace
LIMITE = 300                        # recommended right edge (20 px margin, like on the left)
FLECHE = (264, 217)                 # top left corner of the arrow (9 x 5)
ZOOM = 3

PARAM = {0x09, 0x13, 0x14}          # codes followed by one parameter byte
VARIABLES = {0x09: '999', 0x03: 'Objet', 0x10: '9999'}

BLANC, CYAN, ROUGE, ORANGE, VERT = (255, 255, 255), (90, 220, 255), (255, 70, 70), (255, 170, 40), (110, 220, 110)
GRIS, FOND_INFO = (170, 170, 170), (24, 24, 32)


# ---------------------------------------------------------------------------- font
class Fonte:
    """Glyphs and widths read back from a font PNG exported by the tool."""

    def __init__(self, pol, path):
        if not os.path.exists(path):
            raise Erreur(f'{os.path.basename(path)} missing from the project (run EXTRACT FROM... again)')
        try:
            grille = PO.lire_grille(pol, PO.ouvrir_feuille(pol, path))
        except PO.ErreurPolice as ex:
            raise Erreur(str(ex))
        self.ht, self.glyphes = pol.ht, {}
        for i, c in grille.items():
            marques = [x for x in range(pol.lg) if any(c[y][x] is None for y in range(pol.ht))]
            w = marques[0] if marques else pol.lg
            self.glyphes[pol.premier + i] = ([[1 if v else 0 for v in row] for row in c], w)

    def avance(self, code):
        if code == 0x20:
            return ESPACE
        g = self.glyphes.get(code)
        return g[1] + ECART if g else 8


# ---------------------------------------------------------------------------- project texts
def _codes(texte, noms, profondeur=0):
    """JSON text -> list of (code, color). Names are expanded, variables replaced."""
    out = []
    for m in S.TOK_TEXTE.finditer(texte):
        nom, hx, nl, ch = m.groups()
        if nom:
            n = int(nom, 16)
            if n not in noms or profondeur > 2:
                out.append(('?', ROUGE, f'{{NOM:{nom}}} unknown'))
            else:
                out += [(c, CYAN if col == BLANC else col, x) for c, col, x in _codes(noms[n], noms, profondeur + 1)]
        elif hx:
            out.append(('ctrl', int(hx, 16), None))
        elif nl:
            out.append((0x00, BLANC, None))
        elif ch in S.REV:
            out.append((S.REV[ch], BLANC, None))
        else:
            out.append(('?', ROUGE, f'character missing from the font: {ch!r}'))
    return out


# ---------------------------------------------------------------------------- mise en page
class Page:
    def __init__(self):
        self.lignes = [[]]          # [(code, couleur)]
        self.fleche = False

    def vide(self):
        return all(not l for l in self.lignes) and len(self.lignes) == 1


def mettre_en_page(texte, noms, locuteur_codes):
    """Splits into pages. Returns (pages, codes not displayed, character problems, small font)."""
    toks = _codes(texte, noms)
    pages, caches, problemes = [Page()], [], []
    petite = False

    def nouvelle_page():
        pages.append(Page())

    def prefixe():
        if locuteur_codes and pages[-1].vide():
            pages[-1].lignes[0] += locuteur_codes

    i = 0
    while i < len(toks):
        c, col, info = toks[i]
        if c == 'ctrl':
            code = col
            if code in PARAM:
                i += 1                                   # the parameter is not displayed
                if code == 0x09:
                    prefixe()
                    pages[-1].lignes[-1] += [(S.REV[ch], CYAN) for ch in VARIABLES[0x09]]
                else:
                    caches.append('pause {13}' if code == 0x13 else '{14}')
            elif code == 0x02:
                pages[-1].fleche = True
                nouvelle_page()
                if i + 1 < len(toks) and toks[i + 1][0] == 'ctrl' and toks[i + 1][1] == 0x07:
                    i += 1
            elif code == 0x07:
                if not pages[-1].vide():
                    nouvelle_page()
            elif code in VARIABLES:
                prefixe()
                pages[-1].lignes[-1] += [(S.REV[ch], CYAN) for ch in VARIABLES[code]]
            elif code == 0x0D:
                petite = True
            else:
                caches.append('{%02X}' % code)
        elif c == 0x00:
            prefixe()
            pages[-1].lignes.append([])
        elif c == '?':
            prefixe()
            problemes.append(info)
            pages[-1].lignes[-1].append(('?', ROUGE))
        else:
            prefixe()
            pages[-1].lignes[-1].append((c, col))
        i += 1
    if pages[-1].vide() and len(pages) > 1:
        pages.pop()
    pages[-1].fleche = True
    return pages, caches, problemes, petite


def largeur(fonte, ligne):
    w = sum(fonte.avance(c) if c != '?' else 8 for c, _ in ligne)
    return max(0, w - ECART) if ligne and ligne[-1][0] != 0x20 else w


def analyser(fonte, page, verifier=True):
    """[(start x, end x, state)] per line; state: 'ok', 'limite', 'ecran', 'hors cadre'."""
    res = []
    for n, ligne in enumerate(page.lignes):
        x = X_PREMIERE if n == 0 else X_SUITE
        fin = x + largeur(fonte, ligne)
        etat = 'ok'
        if not verifier:
            pass
        elif fin > ECRAN[0]:
            etat = 'ecran'
        elif fin > LIMITE:
            etat = 'limite'
        if verifier and n >= LIGNES_MAX:
            etat = 'hors cadre'
        res.append((x, fin, etat))
    return res


# ---------------------------------------------------------------------------- drawing
def dessiner_page(fonte, cadre, page, mesures, interligne=INTERLIGNE, zoom=ZOOM):
    im = cadre.copy()
    pix = im.load()
    for n, (ligne, (x, fin, etat)) in enumerate(zip(page.lignes, mesures)):
        y = Y0 + n * interligne
        for c, col in ligne:
            if c == '?':
                for dy in range(fonte.ht):
                    for dx in range(6):
                        if (dx in (0, 5) or dy in (0, fonte.ht - 1)) and 0 <= x + dx < ECRAN[0] and y + dy < ECRAN[1]:
                            pix[x + dx, y + dy] = ROUGE
                x += 8
                continue
            g = fonte.glyphes.get(c)
            if g:
                if etat == 'hors cadre':
                    col = ROUGE
                for dy, row in enumerate(g[0]):
                    for dx, v in enumerate(row):
                        X, Y = x + dx, y + dy
                        if v and 0 <= X < ECRAN[0] and 0 <= Y < ECRAN[1]:
                            pix[X, Y] = ROUGE if X >= LIMITE and col == BLANC else col
            x += fonte.avance(c)
    if page.fleche:
        fx, fy = FLECHE
        for k in range(5):
            for dx in range(k, 9 - k):
                pix[fx + dx, fy + k] = BLANC
    im = im.resize((ECRAN[0] * zoom, ECRAN[1] * zoom), Image.NEAREST)
    d = ImageDraw.Draw(im)
    for yy in range(Y0 * zoom - 6, (Y0 + LIGNES_MAX * INTERLIGNE) * zoom, 8):
        d.line([(LIMITE * zoom, yy), (LIMITE * zoom, yy + 3)], fill=ORANGE)
    return im


ETATS = {'ok': (VERT, 'OK'), 'limite': (ORANGE, 'beyond the recommended edge'),
         'ecran': (ROUGE, 'goes off screen'), 'hors cadre': (ROUGE, f'line {LIGNES_MAX + 1}+: outside the box')}


# ---------------------------------------------------------------------------- speaker
def _locuteur(arg, noms, deux_points):
    if not arg:
        return []
    if re.fullmatch(r'[0-9A-Fa-f]{2}', arg):
        arg = '{NOM:%s}' % arg.upper()
    return [(c, BLANC) for c, _, _ in _codes(arg, noms) if c not in ('ctrl', '?')] + \
           [(c, BLANC) for c, _, _ in _codes(deux_points, noms) if c not in ('ctrl', '?')]
