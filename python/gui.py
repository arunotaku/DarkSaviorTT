"""DS Trad: graphical interface (tkinter, standard library + Pillow like the rest of the tool).

Deux onglets :
  TEXTS  editing of the JSON files of ASSETS\\ (drop-down list), "original" and "translation" preview of the entry
         under the cursor (game font, real names, line breaks, pages), SAVE, GENERATE
  MISC   EXTRACT FROM... (USA or Europe/PAL dump, alone or + JP), location of the xdelta patch, open the dstrad folder

The editor is a single text field: only the "traduction" and "note" fields can be edited, the
rest (ID, original) is protected. Texts are shown as in the JSON (\\n for a line break,
\\" for a quote). Ctrl+Z / Ctrl+Y / Ctrl+C / Ctrl+X / Ctrl+V work, pasting is always
plain text.
"""
import base64
import bisect
import io
import json
import os
import queue
import re
import threading
import time
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import apercu as AP
from . import charset, commandes, fontgui
from . import polices as PO
from . import projet as P
from . import reference as R
from . import textes as T
from .projet import Erreur

TITRE = 'DS Trad 1.1.10'
SESSION = 'ds_trad_session.json'
JSON_FIXES = ['misc.json', 'mini_game.json', 'main_menu.json', 'sound_test.json']
SECTIONS = ('textes', 'messages', 'choix')
BANQUES_DIALOGUE = ('script',)
JSON_GENERIQUE = 'script/PROGRAM.505.json'     # end credits: own preview, not a dialogue
ZOOM_APERCU = 2
CROP = (146, 228)                       # rows of the 320 x 240 screen shown in the dialogue preview
NOM_XDELTA = 'Dark Savior Translated.xdelta'
AUTOSAVE_MS = 5000                      # Auto Save: interval when the box is checked

# colors
BG, PANEL, FG, DIM = '#1b1c1f', '#26282c', '#e8e8e8', '#9aa0a6'
SEL, ACCENT, VERT, ROUGE_UI, ORANGE_UI = '#34505f', '#6ab0d4', '#8fd16f', '#ff6b6b', '#ffb454'


# ============================================================================ utilitaires
def echapper(s):
    """Text -> text as it is written in the JSON (\\n, \\\")."""
    return json.dumps(s or '', ensure_ascii=False)[1:-1]


def depuis_json(brut):
    """Displayed text -> real text. Raises ValueError if the JSON writing is invalid."""
    return json.loads('"' + brut + '"')


def proteger(s, avant=''):
    """Prepares typed or pasted text: line breaks -> \\n, unprotected quotes -> \\\"."""
    s = s.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n').replace('\t', ' ')
    s = ''.join(c for c in s if ord(c) >= 32)
    out, prev = [], avant
    for c in s:
        if c == '"':
            barres = len(prev) - len(prev.rstrip('\\'))
            out.append('"' if barres % 2 else '\\"')
        else:
            out.append(c)
        prev = (prev + out[-1])[-8:]
    return ''.join(out)


def png_tk(im):
    buf = io.BytesIO()
    im.save(buf, 'PNG')
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


def noms_depuis(data, original):
    """Names of misc.json (original or translation) and ":" of the dialogues."""
    noms, deux_points = {}, ': '
    for e in data.get('textes', []):
        if isinstance(e.get('id'), int):
            noms[e['id']] = e.get('original', '') if original else (P.traduction(e) or e.get('original', ''))
    for e in data.get('choix', []):
        if T.id_choix(e.get('id')) == 'Colon':
            deux_points = e.get('original', ': ') if original else (P.traduction(e) or e.get('original', ': '))
    return noms, deux_points


def lister_json(assets):
    noms = list(JSON_FIXES)
    dossier = os.path.join(assets, P.SCRIPT)
    if os.path.isdir(dossier):
        noms += [P.SCRIPT + '/' + f for f in sorted(os.listdir(dossier))
                 if re.fullmatch(r'PROGRAM\.5\d\d\.json', f)]
    return [n for n in noms if os.path.exists(os.path.join(assets, *n.split('/')))]


# ============================================================================ preview
class Apercu:
    """Draws a text with the game fonts (no background image). The fonts are read again when
    the PNG changes."""

    def __init__(self, assets):
        self.assets = assets
        self.fontes = {}

    def fonte(self, i):
        pol = PO.POLICES[i]
        path = os.path.join(self.assets, pol.png)
        try:
            mt = os.path.getmtime(path)
        except OSError:
            mt = None
        c = self.fontes.get(i)
        if c and c[0] == mt:
            return c[1]
        f = AP.Fonte(pol, path)                  # Erreur if the PNG is missing
        self.fontes[i] = (mt, f)
        return f

    def _info(self, lignes):
        return lignes

    def dialogue(self, texte, noms, locuteur):
        """[(PIL image, [(text, color)])]: one image per page of the dialogue box."""
        from PIL import Image
        fontes = (self.fonte(0), self.fonte(1))
        pages, caches, problemes, petite = AP.mettre_en_page(texte, noms, locuteur)
        fonte = fontes[1] if petite else fontes[0]
        noir = Image.new('RGB', AP.ECRAN, (0, 0, 0))
        res = []
        for k, page in enumerate(pages):
            mes = AP.analyser(fonte, page, verifier=not petite)
            im = AP.dessiner_page(fonte, noir, page, mes, 12 if petite else AP.INTERLIGNE, zoom=ZOOM_APERCU)
            im = im.crop((0, CROP[0] * ZOOM_APERCU, AP.ECRAN[0] * ZOOM_APERCU, CROP[1] * ZOOM_APERCU))
            infos = []
            for n, (x, fin, etat) in enumerate(mes):
                if etat != 'ok':
                    infos.append((f'page {k + 1}, line {n + 1}: {AP.ETATS[etat][1]} (x={fin})',
                                  ROUGE_UI if etat in ('ecran', 'hors cadre') else ORANGE_UI))
            res.append((im, infos))
        extra = [(f'! {p}', ROUGE_UI) for p in problemes]
        if caches:
            extra.append(('Codes not displayed: ' + ' '.join(dict.fromkeys(caches)), DIM))
        if petite:
            extra.append(('{0D}: small 8x12 font (menu position not checked)', DIM))
        res[-1][1].extend(extra)
        return res

    def generique(self, texte):
        """One line of the end credits, centered on the screen, with the colors of fonts_credits.png."""
        from PIL import Image
        pol = PO.POLICE_GENERIQUE
        path = os.path.join(self.assets, pol.png)
        try:
            mt = os.path.getmtime(path)
        except OSError:
            raise Erreur(f'{pol.png} missing from the project (run EXTRACT FROM... again)')
        c = self.fontes.get('generique')
        if not c or c[0] != mt:
            try:
                grille = PO.lire_grille(pol, PO.ouvrir_feuille(pol, path))
            except PO.ErreurPolice as ex:
                raise Erreur(str(ex))
            glyphes = {}
            for i, case in grille.items():
                px, w = PO._largeur_marquee(pol, case)
                glyphes[pol.premier + i] = (px, pol.lg if w is None else w)
            c = (mt, glyphes)
            self.fontes['generique'] = c
        glyphes = c[1]
        try:
            ws, accents = T.gen_depuis_texte(texte)
        except ValueError as ex:
            raise Erreur(str(ex))
        larg = T.gen_largeur(ws, {k: v[1] for k, v in glyphes.items()})
        im = Image.new('RGB', (T.GEN_ECRAN, 28), (0, 0, 0))
        pix = im.load()
        x, j = (T.GEN_ECRAN - larg) // 2, 0
        while j < len(ws):
            k = ws[j]
            if k in (1, 2) and j + 1 < len(ws):
                x += ws[j + 1] if k == 1 else -ws[j + 1]
                j += 2
                continue
            j += 1
            if k in glyphes:
                px, w = glyphes[k]
                for dy, row in enumerate(px):
                    for dx, v in enumerate(row[:w]):
                        if v and 0 <= x + dx < im.size[0]:
                            pix[x + dx, 2 + dy] = pol.couleurs.couleur(v)
                x += w - 2
        im = im.resize((im.size[0] * ZOOM_APERCU, im.size[1] * ZOOM_APERCU), Image.NEAREST)
        infos = [(f'width: {larg} px (at most {T.GEN_ECRAN}; widest English line: 340)',
                  ROUGE_UI if larg > T.GEN_ECRAN else DIM)]
        if accents:
            infos.append(('Accents replaced by the base letter (the credits font has none)', ORANGE_UI))
        infos.append(('approximation: colors of the sheet, line centered', DIM))
        return [(im, infos)]

    def simple(self, texte, noms, i_police, note=''):
        """Lines of text on a black background (screens without a dialogue box). Indicative width."""
        from PIL import Image
        try:
            fonte = self.fonte(i_police)
        except Erreur:
            fonte, note = self.fonte(0), 'font missing: dialogue font used'
        lignes, problemes, caches = [[]], [], []
        for c, col, info in AP._codes(texte, noms):
            if c == 'ctrl':
                caches.append('{%02X}' % col)
            elif c == 0x00:
                lignes.append([])
            elif c == '?':
                lignes[-1].append(('?', AP.ROUGE))
                problemes.append(info)
            else:
                lignes[-1].append((c, col))
        h = fonte.ht + 2
        im = Image.new('RGB', (AP.ECRAN[0], 8 + h * len(lignes)), (0, 0, 0))
        pix = im.load()
        larg = 0
        for n, ligne in enumerate(lignes):
            x, y = 8, 4 + n * h
            for c, col in ligne:
                g = fonte.glyphes.get(c) if c != '?' else None
                if g:
                    for dy, row in enumerate(g[0]):
                        for dx, v in enumerate(row):
                            if v and x + dx < im.size[0] and y + dy < im.size[1]:
                                pix[x + dx, y + dy] = col
                elif c == '?':
                    for dy in range(fonte.ht):
                        for dx in range(6):
                            if (dx in (0, 5) or dy in (0, fonte.ht - 1)) and x + dx < im.size[0]:
                                pix[x + dx, y + dy] = AP.ROUGE
                    x += 8
                    continue
                x += fonte.avance(c)
            larg = max(larg, x - 8)
        im = im.resize((im.size[0] * ZOOM_APERCU, im.size[1] * ZOOM_APERCU), Image.NEAREST)
        infos = [(f'! {p}', ROUGE_UI) for p in problemes]
        if caches:
            infos.append(('Codes not displayed: ' + ' '.join(dict.fromkeys(caches)), DIM))
        infos.append((f'width of the longest line: {larg} px' + (f' ({note})' if note else ''), DIM))
        return [(im, infos)]


# ============================================================================ editor
class Editeur:
    """Single text area: JSON entries, only "traduction" and "note" can be edited."""

    def __init__(self, parent, app):
        self.app = app
        f = tk.Frame(parent, bg=PANEL)
        self.frame = f
        sb = tk.Scrollbar(f, orient='vertical')
        t = tk.Text(f, wrap='word', bg=PANEL, fg=FG, insertbackground='#ffffff', relief='flat', undo=True,
                    autoseparators=True, maxundo=-1, padx=14, pady=10, font=('Segoe UI', 10),
                    selectbackground='#3f6f8f', selectforeground='#ffffff', yscrollcommand=sb.set,
                    spacing1=1, spacing3=1, exportselection=False)
        sb.config(command=t.yview)
        sb.pack(side='right', fill='y')
        t.pack(side='left', fill='both', expand=True)
        self.t = t
        t.tag_configure('id', font=('Segoe UI', 11, 'bold'), foreground=ACCENT, spacing1=10)
        t.tag_configure('meta', foreground=DIM, font=('Segoe UI', 9))
        t.tag_configure('lab', foreground=DIM)
        t.tag_configure('orig', foreground='#c7c7c7')
        t.tag_configure('section', font=('Segoe UI', 12, 'bold'), foreground=VERT, spacing1=14)
        t.tag_configure('cur', background=SEL)
        t.tag_configure('found', background='#6b5b1f')
        t.tag_configure('foundcur', background='#a58a1a', foreground='#ffffff')
        t.tag_raise('sel')
        t.tag_raise('found')
        t.tag_raise('foundcur')
        self.entrees = []                # {'sec', 'e', 'l0', 'lt', 'ln'}
        self.debuts = []
        self.k = None
        t.bind('<Key>', self.touche)
        t.bind('<<Paste>>', self.coller)
        t.bind('<<Cut>>', self.couper)
        for seq in ('<Control-z>', '<Control-Z>'):
            t.bind(seq, lambda e: self.annuler(False))
        for seq in ('<Control-y>', '<Control-Shift-Z>'):
            t.bind(seq, lambda e: self.annuler(True))
        t.bind('<Control-a>', self.tout_selectionner)
        t.bind('<Control-A>', self.tout_selectionner)
        t.bind('<ButtonRelease-1>', lambda e: self.curseur())
        t.bind('<KeyRelease>', lambda e: self.curseur())
        t.bind('<<Modified>>', self.modifie)

    # ---------------------------------------------------------------- contenu
    def vider(self):
        t = self.t
        t.configure(state='normal')
        t.delete('1.0', 'end')
        for m in list(t.mark_names()):
            if re.fullmatch(r'[tn]\d+[se]', m):
                t.mark_unset(m)
        self.entrees, self.debuts, self.k = [], [], None

    def charger(self, data):
        t = self.t
        self.vider()
        ligne = 1
        for sec in SECTIONS:
            liste = data.get(sec)
            if not isinstance(liste, list) or not liste:
                continue
            if sec != 'textes' or len([s for s in SECTIONS if data.get(s)]) > 1:
                t.insert('end', f'« {sec} »\n', 'section')
                ligne += 1
            for e in liste:
                if not isinstance(e, dict):
                    continue
                en = {'sec': sec, 'e': e, 'l0': ligne, 'lt': ligne + 2, 'ln': ligne + 3}
                meta = ''.join(f'   {e[c]}' for c in ('nom_code', 'categorie') if e.get(c))
                t.insert('end', f'ID {e.get("id")}', 'id')
                if meta:
                    t.insert('end', meta, 'meta')
                t.insert('end', '\n"original": "', 'lab')
                t.insert('end', echapper(e.get('original')), 'orig')
                t.insert('end', '"\n', 'lab')
                pre_t = '"traduction": "'
                t.insert('end', pre_t, 'lab')
                t.insert('end', echapper(e.get('traduction')))
                t.insert('end', '"\n', 'lab')
                pre_n = '"note": "'
                t.insert('end', pre_n, 'lab')
                t.insert('end', echapper(e.get('note')))
                t.insert('end', '"\n', 'lab')
                en['pt'], en['pn'] = len(pre_t), len(pre_n)
                en['vt'], en['vn'] = len(echapper(e.get('traduction'))), len(echapper(e.get('note')))
                self.entrees.append(en)
                self.debuts.append(ligne)
                ligne += 4
        for k, en in enumerate(self.entrees):
            for p, pre, val, lg in (('t', 'pt', 'vt', 'lt'), ('n', 'pn', 'vn', 'ln')):
                a = f'{en[lg]}.{en[pre]}'
                b = f'{en[lg]}.{en[pre] + en[val]}'
                t.mark_set(f'{p}{k}s', a)
                t.mark_gravity(f'{p}{k}s', 'left')
                t.mark_set(f'{p}{k}e', b)
                t.mark_gravity(f'{p}{k}e', 'right')
        t.edit_reset()
        t.edit_modified(False)

    # ---------------------------------------------------------------- editable regions
    def _entree(self, idx):
        l = int(self.t.index(idx).split('.')[0])
        k = bisect.bisect_right(self.debuts, l) - 1
        if k < 0 or l > self.debuts[k] + 3:
            return None, l
        return k, l

    def region(self, idx):
        """(start mark, end mark) of the editable field that contains idx, otherwise None."""
        t = self.t
        k, l = self._entree(idx)
        if k is None:
            return None
        en = self.entrees[k]
        p = 't' if l == en['lt'] else 'n' if l == en['ln'] else None
        if p is None:
            return None
        s, e = f'{p}{k}s', f'{p}{k}e'
        if t.compare(idx, '>=', s) and t.compare(idx, '<=', e):
            return s, e
        return None

    def permis(self, a, b):
        ra, rb = self.region(a), self.region(b)
        return ra is not None and ra == rb

    def valeur_brute(self, k, p):
        return self.t.get(f'{p}{k}s', f'{p}{k}e')

    # ---------------------------------------------------------------- frappe
    def touche(self, ev):
        ks, ch = ev.keysym, ev.char
        if ks in ('Return', 'KP_Enter'):
            # Ctrl/Shift+Enter: {02}{07} (like Enter inserts \n)
            self.inserer('{02}{07}' if ev.state & 0x5 else '\\n', brut=True)
            return 'break'
        if ks == 'BackSpace':
            self.supprimer(-1)
            return 'break'
        if ks == 'Delete':
            self.supprimer(1)
            return 'break'
        if ks in ('Tab', 'ISO_Left_Tab'):
            return 'break'
        if ch and ord(ch) >= 32 and ch != '\x7f':
            self.inserer(ch)
            return 'break'
        if ch and ord(ch) < 32:
            if ks.lower() in ('c', 'x', 'v', 'a', 'z', 'y', 'f', 's', 'g'):
                return None
            return 'break'
        return None

    def selection(self):
        r = self.t.tag_ranges('sel')
        return (str(r[0]), str(r[1])) if r else None

    def inserer(self, s, brut=False):
        t = self.t
        sel = self.selection()
        if sel:
            if not self.permis(*sel):
                t.bell()
                return
            t.delete(*sel)
            t.mark_set('insert', sel[0])
        r = self.region('insert')
        if r is None:
            t.bell()
            return
        if not brut:
            s = proteger(s, t.get(r[0], 'insert'))
        if s:
            t.insert('insert', s)
            t.see('insert')

    def supprimer(self, sens):
        t = self.t
        sel = self.selection()
        if sel:
            if self.permis(*sel):
                t.delete(*sel)
                t.mark_set('insert', sel[0])
            else:
                t.bell()
            return
        r = self.region('insert')
        if r is None:
            t.bell()
            return
        if sens < 0 and t.compare('insert', '>', r[0]):
            t.delete('insert-1c', 'insert')
        elif sens > 0 and t.compare('insert', '<', r[1]):
            t.delete('insert')
        else:
            t.bell()

    def coller(self, ev=None):
        try:
            s = self.t.clipboard_get()
        except tk.TclError:
            return 'break'
        self.inserer(s)
        return 'break'

    def couper(self, ev=None):
        sel = self.selection()
        if sel and self.permis(*sel):
            self.t.clipboard_clear()
            self.t.clipboard_append(self.t.get(*sel))
            self.supprimer(0)
        elif sel:
            self.t.clipboard_clear()
            self.t.clipboard_append(self.t.get(*sel))
        return 'break'

    def annuler(self, refaire):
        try:
            self.t.edit_redo() if refaire else self.t.edit_undo()
        except tk.TclError:
            pass
        self.curseur()
        self.app.programmer_apercu()
        return 'break'

    def tout_selectionner(self, ev=None):
        self.t.tag_add('sel', '1.0', 'end-1c')
        return 'break'

    def modifie(self, ev=None):
        if self.t.edit_modified():
            self.t.edit_modified(False)
            self.app.contenu_modifie()

    # ---------------------------------------------------------------- current entry
    def curseur(self):
        k, _ = self._entree('insert')
        self.aller(k, deplacer=False)

    def aller(self, k, deplacer=True):
        t = self.t
        if k != self.k:
            t.tag_remove('cur', '1.0', 'end')
            if k is not None:
                en = self.entrees[k]
                t.tag_add('cur', f'{en["l0"]}.0', f'{en["l0"] + 4}.0')
            self.k = k
            self.app.programmer_apercu()
        if deplacer and k is not None:
            en = self.entrees[k]
            t.mark_set('insert', f'{en["lt"]}.{en["pt"]}')
            t.yview(f'{en["l0"]}.0')

    def numero_entree(self, ident):
        for k, en in enumerate(self.entrees):
            if str(en['e'].get('id')) == str(ident):
                return k
        return None

    def texte_courant(self, k):
        """Translation of entry k as edited (None if the JSON writing is invalid)."""
        try:
            return depuis_json(self.valeur_brute(k, 't'))
        except ValueError:
            return None

    # ---------------------------------------------------------------- recherche
    def chercher(self, motif, sens=1, depuis_curseur=True):
        """Highlights all occurrences, puts the cursor on the next one. Returns the count."""
        t = self.t
        t.tag_remove('found', '1.0', 'end')
        t.tag_remove('foundcur', '1.0', 'end')
        if not motif:
            return 0
        n, pos = 0, '1.0'
        while n < 3000:
            i = t.search(motif, pos, stopindex='end', nocase=True)
            if not i:
                break
            fin = f'{i}+{len(motif)}c'
            t.tag_add('found', i, fin)
            pos = fin
            n += 1
        if not n:
            return 0
        if sens > 0:
            i = t.search(motif, 'insert+1c' if depuis_curseur else 'insert', stopindex='end', nocase=True) \
                or t.search(motif, '1.0', stopindex='end', nocase=True)
        else:
            i = t.search(motif, 'insert', stopindex='1.0', nocase=True, backwards=True) \
                or t.search(motif, 'end', stopindex='1.0', nocase=True, backwards=True)
        if i:
            t.tag_add('foundcur', i, f'{i}+{len(motif)}c')
            t.mark_set('insert', i)
            t.see(i)
            self.curseur()
        return n


# ============================================================================ application
class App:
    def __init__(self, racine):
        self.dir = racine
        self.assets = os.path.join(racine, R.PROJ)
        self.cfg = self.lire_session()
        self.fichier = None              # relative name of the open JSON
        self.data = None
        self.mtime = None
        self.modifie = False
        self.apercu_job = None
        self.autosave_job = None
        self.recherche_visible = False
        self.tache = None
        self.q = queue.Queue()
        self.fen_journal = None
        self.rendu = Apercu(self.assets)
        self.images = []

        self.root = root = tk.Tk()
        root.title(TITRE)
        root.configure(bg=BG)
        root.geometry(self.cfg.get('geometrie') or '1280x800')
        root.minsize(1310, 753)
        self.styles()
        self.entete()
        self.corps = tk.Frame(root, bg=BG)
        self.corps.pack(fill='both', expand=True)
        self.page_texts = self.construire_texts(self.corps)
        self.page_misc = self.construire_misc(self.corps)
        self.page_fonts = fontgui.PageFonts(self.corps, self)
        try:
            charset.appliquer(self.assets)
        except Erreur:
            pass                                  # reported in the FONTS tab and by GENERATE
        root.protocol('WM_DELETE_WINDOW', self.fermer)
        root.bind('<Control-s>', lambda e: self.sauver() and None)
        root.bind('<Control-f>', lambda e: self.basculer_recherche(True))
        self.afficher_onglet(self.cfg.get('onglet', 'TEXTS'))
        self.remplir_liste()
        self.maj_misc()
        root.after(50, self.ouvrir_derniere)
        root.after(AUTOSAVE_MS, self.cycle_autosave)

    # ---------------------------------------------------------------- session
    def lire_session(self):
        try:
            return json.load(open(os.path.join(self.dir, SESSION), encoding='utf-8'))
        except (OSError, ValueError):
            return {}

    def ecrire_session(self):
        try:
            self.cfg['geometrie'] = self.root.geometry()
            self.cfg['autosave'] = bool(self.var_auto.get())
            self.cfg['locuteur'] = self.var_loc.get()
            if self.fichier and self.editeur.k is not None:
                self.cfg['json'] = self.fichier
                self.cfg.setdefault('entrees', {})[self.fichier] = self.editeur.entrees[self.editeur.k]['e'].get('id')
            json.dump(self.cfg, open(os.path.join(self.dir, SESSION), 'w', encoding='utf-8'), indent=1)
        except (OSError, tk.TclError):
            pass

    # ---------------------------------------------------------------- mise en page
    def styles(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use('clam')
        except tk.TclError:
            pass
        st.configure('TCombobox', fieldbackground=PANEL, background=PANEL, foreground=FG, arrowcolor=FG,
                     bordercolor='#3a3d42', lightcolor=PANEL, darkcolor=PANEL, padding=5)
        st.map('TCombobox', fieldbackground=[('readonly', PANEL)], foreground=[('readonly', FG)],
               selectbackground=[('readonly', PANEL)], selectforeground=[('readonly', FG)])
        self.root.option_add('*TCombobox*Listbox.background', PANEL)
        self.root.option_add('*TCombobox*Listbox.foreground', FG)
        self.root.option_add('*TCombobox*Listbox.selectBackground', SEL)
        self.root.option_add('*TCombobox*Listbox.font', ('Segoe UI', 10))

    def bouton(self, parent, texte, cmd, fond=PANEL, fg=FG, **kw):
        b = tk.Button(parent, text=texte, command=cmd, bg=fond, fg=fg, activebackground='#3a3d42',
                      activeforeground=FG, relief='flat', bd=0, padx=18, pady=8, cursor='hand2',
                      font=kw.pop('font', ('Segoe UI', 10, 'bold')), **kw)
        return b

    def entete(self):
        h = tk.Frame(self.root, bg=BG)
        h.pack(fill='x', padx=18, pady=(12, 6))
        tk.Label(h, text=TITRE, bg=BG, fg=FG, font=('Segoe UI', 20)).pack(side='left')
        self.onglets = {}
        for nom in ('TEXTS', 'FONTS', 'MISC'):
            b = tk.Label(h, text=nom, bg=PANEL, fg=FG, font=('Segoe UI', 11), padx=16, pady=6, cursor='hand2')
            b.pack(side='left', padx=(14 if nom == 'TEXTS' else 6, 0), pady=(6, 0))
            b.bind('<Button-1>', lambda e, n=nom: self.afficher_onglet(n))
            self.onglets[nom] = b

    def afficher_onglet(self, nom):
        self.onglet = nom
        self.cfg['onglet'] = nom
        for n, b in self.onglets.items():
            b.configure(bg=SEL if n == nom else PANEL)
        self.page_texts.pack_forget()
        self.page_misc.pack_forget()
        self.page_fonts.pack_forget()
        page = {'TEXTS': self.page_texts, 'FONTS': self.page_fonts}.get(nom, self.page_misc)
        page.pack(fill='both', expand=True)
        if nom == 'FONTS':
            self.page_fonts.montrer()

    # ---------------------------------------------------------------- onglet TEXTS
    def construire_texts(self, parent):
        page = tk.Frame(parent, bg=BG)
        self.pied(page)
        droite = tk.Frame(page, bg=BG, width=680)
        droite.pack(side='right', fill='y', padx=(8, 18))
        droite.pack_propagate(False)
        gauche = tk.Frame(page, bg=BG)
        gauche.pack(side='left', fill='both', expand=True, padx=(18, 8))

        barre = tk.Frame(gauche, bg=BG)
        barre.pack(fill='x', pady=(4, 8))
        self.var_json = tk.StringVar()
        self.combo = ttk.Combobox(barre, textvariable=self.var_json, state='readonly', width=34,
                                  font=('Segoe UI', 10))
        self.combo.pack(side='left')
        self.combo.bind('<<ComboboxSelected>>', lambda e: self.changer_json(self.var_json.get()))
        self.loupe = tk.Canvas(barre, width=34, height=34, bg=BG, highlightthickness=0, cursor='hand2')
        self.loupe.create_oval(8, 6, 22, 20, outline=FG, width=2)
        self.loupe.create_line(21, 19, 28, 27, fill=FG, width=3)
        self.loupe.pack(side='right')
        self.loupe.bind('<Button-1>', lambda e: self.basculer_recherche())
        self.cadre_recherche = tk.Frame(barre, bg=BG)
        self.var_rech = tk.StringVar()
        self.champ_rech = tk.Entry(self.cadre_recherche, textvariable=self.var_rech, bg=PANEL, fg=FG,
                                   insertbackground=FG, relief='flat', font=('Segoe UI', 10), width=26,
                                   highlightthickness=1, highlightbackground='#3a3d42', highlightcolor=ACCENT)
        self.champ_rech.pack(side='left', ipady=4)
        self.lbl_rech = tk.Label(self.cadre_recherche, text='', bg=BG, fg=DIM, font=('Segoe UI', 9), width=9)
        self.lbl_rech.pack(side='left')
        self.var_rech.trace_add('write', lambda *a: self.rechercher(1, False))
        self.champ_rech.bind('<Return>', lambda e: self.rechercher(1))
        self.champ_rech.bind('<Shift-Return>', lambda e: self.rechercher(-1))
        self.champ_rech.bind('<Escape>', lambda e: self.basculer_recherche(False))

        self.editeur = Editeur(gauche, self)
        self.editeur.frame.pack(fill='both', expand=True)

        # preview
        haut = tk.Frame(droite, bg=BG)
        haut.pack(fill='x', pady=(4, 4))
        tk.Label(haut, text='Speaker', bg=BG, fg=DIM, font=('Segoe UI', 9)).pack(side='left')
        self.var_loc = tk.StringVar(value=self.cfg.get('locuteur', ''))
        e = tk.Entry(haut, textvariable=self.var_loc, bg=PANEL, fg=FG, insertbackground=FG, relief='flat',
                     width=12, font=('Segoe UI', 10), highlightthickness=1, highlightbackground='#3a3d42',
                     highlightcolor=ACCENT)
        e.pack(side='left', padx=8, ipady=3)
        tk.Label(haut, text='name or no. of misc.json (Jack, 0C...)', bg=BG, fg=DIM,
                 font=('Segoe UI', 9)).pack(side='left')
        self.var_loc.trace_add('write', lambda *a: self.programmer_apercu())
        zone = tk.Frame(droite, bg=BG)
        zone.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(zone, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(zone, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)
        self.panneau = tk.Frame(self.canvas, bg=BG)
        self.canvas.create_window((0, 0), window=self.panneau, anchor='nw')
        self.panneau.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Enter>', lambda e: self.canvas.bind_all('<MouseWheel>', self.molette))
        self.canvas.bind('<Leave>', lambda e: self.canvas.unbind_all('<MouseWheel>'))
        return page

    def molette(self, ev):
        self.canvas.yview_scroll(-1 if ev.delta > 0 else 1, 'units')

    def pied(self, parent):
        p = tk.Frame(parent, bg=BG)
        p.pack(fill='x', padx=18, pady=(6, 14), side='bottom')
        self.var_auto = tk.BooleanVar(value=bool(self.cfg.get('autosave', False)))
        tk.Checkbutton(p, text='Auto Save', variable=self.var_auto, bg=BG, fg=FG, selectcolor=PANEL,
                       activebackground=BG, activeforeground=FG, font=('Segoe UI', 12), bd=0,
                       highlightthickness=0).pack(side='left')
        self.lbl_etat = tk.Label(p, text='', bg=BG, fg=DIM, font=('Segoe UI', 9))
        self.lbl_etat.pack(side='left', padx=16)
        self.btn_gen = self.bouton(p, 'GENERATE', self.generer, fond='#7cc46a', fg='#10210b',
                                   font=('Segoe UI', 14, 'bold'))
        self.btn_gen.pack(side='right')
        self.btn_save = self.bouton(p, 'SAVE', lambda: self.sauver(), font=('Segoe UI', 12))
        self.btn_save.pack(side='right', padx=(0, 10))

    def statut(self, texte, couleur=DIM):
        self.lbl_etat.configure(text=texte, fg=couleur)

    # ---------------------------------------------------------------- JSON ouvert
    def remplir_liste(self):
        noms = lister_json(self.assets)
        self.combo.configure(values=[n.replace('/', '\\') for n in noms])
        self.liste = noms

    def ouvrir_derniere(self):
        if not self.liste:
            self.statut(f'No JSON in {R.PROJ}\\: MISC tab, EXTRACT FROM...', ORANGE_UI)
            self.editeur.vider()
            self.editeur.t.insert('end', f'No JSON found in {R.PROJ}\\.\n\n'
                                  'MISC tab > EXTRACT FROM... to create them from the ROM.')
            return
        nom = self.cfg.get('json')
        self.ouvrir(nom if nom in self.liste else self.liste[0], self.cfg.get('entrees', {}).get(nom))

    def chemin_json(self, nom):
        return os.path.join(self.assets, *nom.split('/'))

    def changer_json(self, affiche):
        nom = affiche.replace('\\', '/')
        if nom == self.fichier:
            return
        if not self.confirmer_fermeture():
            self.var_json.set((self.fichier or '').replace('/', '\\'))
            return
        self.ouvrir(nom, self.cfg.get('entrees', {}).get(nom))

    def ouvrir(self, nom, ident=None):
        self.root.configure(cursor='watch')
        self.root.update_idletasks()
        try:
            path = self.chemin_json(nom)
            try:
                data = P.lire_json(path)
            except Erreur as ex:
                messagebox.showerror(TITRE, str(ex), parent=self.root)
                self.var_json.set((self.fichier or '').replace('/', '\\'))
                return
            self.fichier, self.data = nom, data
            self.mtime = os.path.getmtime(path)
            self.var_json.set(nom.replace('/', '\\'))
            self.editeur.charger(data)
            self.modifie = False
            self.maj_titre()
            k = self.editeur.numero_entree(ident) if ident is not None else None
            self.editeur.aller(k if k is not None else (0 if self.editeur.entrees else None))
            self.statut(f'{len(self.editeur.entrees)} entries')
            self.rechercher(1, False)
        finally:
            self.root.configure(cursor='')

    def maj_titre(self):
        self.root.title(TITRE + (' *' if self.modifie else ''))

    def contenu_modifie(self):
        if not self.modifie:
            self.modifie = True
            self.maj_titre()
        self.programmer_apercu()

    def cycle_autosave(self):
        """Auto Save: every AUTOSAVE_MS, if the box is checked and there are changes."""
        try:
            if self.var_auto.get() and self.modifie and not self.tache:
                self.sauver(silencieux=True)
        finally:
            self.root.after(AUTOSAVE_MS, self.cycle_autosave)

    def confirmer_fermeture(self):
        if not self.modifie:
            return True
        r = messagebox.askyesnocancel(TITRE, f'{self.fichier} has unsaved changes.\n'
                                      'Save them?', parent=self.root)
        if r is None:
            return False
        return self.sauver() if r else True

    def fermer(self):
        if not self.confirmer_fermeture():
            return
        self.ecrire_session()
        self.root.destroy()

    # ---------------------------------------------------------------- sauvegarde
    def sauver(self, silencieux=False):
        """Writes the open JSON. Returns True if the file is up to date."""
        self.autosave_job = None
        if not self.fichier or self.data is None:
            return True
        ed = self.editeur
        valeurs, erreurs = [], []
        for k, en in enumerate(ed.entrees):
            for p, champ in (('t', 'traduction'), ('n', 'note')):
                try:
                    valeurs.append((en, champ, depuis_json(ed.valeur_brute(k, p))))
                except ValueError as ex:
                    erreurs.append((k, champ, str(ex)))
        if erreurs and silencieux:
            self.statut(f'Auto Save waiting: invalid writing (ID {ed.entrees[erreurs[0][0]]["e"].get("id")})',
                        ORANGE_UI)
            return False
        if erreurs:
            k, champ, msg = erreurs[0]
            ed.aller(k)
            en = ed.entrees[k]
            ed.t.mark_set('insert', f'{en["lt" if champ == "traduction" else "ln"]}.0 lineend-1c')
            ed.t.see('insert')
            messagebox.showerror(TITRE, f'ID {en["e"].get("id")}, "{champ}": invalid writing '
                                 f'({msg}).\nQuote: write \\" ; line break: \\n.\n'
                                 f'{len(erreurs)} problem(s) in total, nothing is saved.', parent=self.root)
            return False
        path = self.chemin_json(self.fichier)
        try:
            if abs(os.path.getmtime(path) - self.mtime) > 0.5 and not silencieux:
                if not messagebox.askyesno(TITRE, f'{self.fichier} was modified by another program since '
                                           f'it was opened.\nOverwrite it with the DS Trad version?',
                                           parent=self.root):
                    return False
            elif abs(os.path.getmtime(path) - self.mtime) > 0.5:
                self.statut('File modified elsewhere: use SAVE', ORANGE_UI)
                return False
        except OSError:
            pass
        for en, champ, val in valeurs:
            e = en['e']
            if (e.get(champ) or '') != val:
                e[champ] = val
        tmp = path + '.tmp'
        try:
            P.ecrire_json(tmp, self.data)
            os.replace(tmp, path)
            self.mtime = os.path.getmtime(path)
        except OSError as ex:
            messagebox.showerror(TITRE, f'Cannot write: {ex}', parent=self.root)
            return False
        self.modifie = False
        self.maj_titre()
        self.statut(f'Saved at {time.strftime("%H:%M:%S")}', VERT)
        return True

    # ---------------------------------------------------------------- recherche
    def basculer_recherche(self, forcer=None):
        vis = (not self.recherche_visible) if forcer is None else forcer
        self.recherche_visible = vis
        if vis:
            self.cadre_recherche.pack(side='right', padx=(0, 6))
            self.champ_rech.focus_set()
            self.champ_rech.select_range(0, 'end')
        else:
            self.cadre_recherche.pack_forget()
            self.editeur.chercher('')
            self.lbl_rech.configure(text='')
            self.editeur.t.focus_set()

    def rechercher(self, sens, depuis_curseur=True):
        motif = self.var_rech.get()
        n = self.editeur.chercher(motif, sens, depuis_curseur) if self.recherche_visible else 0
        self.lbl_rech.configure(text=(f'{n}' + ('+' if n >= 3000 else '') + ' found') if motif else '')

    # ---------------------------------------------------------------- preview
    def programmer_apercu(self):
        if self.apercu_job:
            self.root.after_cancel(self.apercu_job)
        self.apercu_job = self.root.after(200, self.maj_apercu)

    def titre_apercu(self, cle, texte):
        """Collapsible title: ▼ expanded, ▶ minimized (state kept in the session)."""
        ouvert = self.cfg.get('apercu_' + cle, True)
        lb = tk.Label(self.panneau, text=('\u25BC  ' if ouvert else '\u25B6  ') + texte, bg=BG, fg=FG,
                      font=('Segoe UI', 18), anchor='w', cursor='hand2')
        lb.pack(fill='x', pady=(12, 4))
        lb.bind('<Button-1>', lambda e: self.basculer_apercu(cle))
        return ouvert

    def basculer_apercu(self, cle):
        self.cfg['apercu_' + cle] = not self.cfg.get('apercu_' + cle, True)
        self.maj_apercu()

    def message_apercu(self, texte, couleur=DIM):
        tk.Label(self.panneau, text=texte, bg=BG, fg=couleur, font=('Segoe UI', 10), anchor='w', justify='left',
                 wraplength=640).pack(fill='x', pady=2)

    def maj_apercu(self):
        self.apercu_job = None
        for w in self.panneau.winfo_children():
            w.destroy()
        self.images = []
        ed = self.editeur
        k = ed.k
        if k is None or not self.fichier:
            return
        try:
            from PIL import Image  # noqa: F401
        except ImportError:
            self.message_apercu('Pillow is required for the preview (pip install pillow).', ROUGE_UI)
            return
        e = ed.entrees[k]['e']
        original = e.get('original') or ''
        trad = ed.texte_courant(k)
        generique = self.fichier == JSON_GENERIQUE
        dialogue = self.fichier.split('/')[0] in BANQUES_DIALOGUE and not generique
        i_police = {'main_menu.json': 2, 'sound_test.json': 3}.get(self.fichier, 0)
        note = '' if dialogue or i_police == 0 and self.fichier == 'misc.json' else \
            'approximation: game position and spacing not checked'
        # names: misc.json from disk, or what is being edited if it is the open file
        try:
            if self.fichier == 'misc.json':
                brut = {'textes': [{'id': en['e'].get('id'), 'original': en['e'].get('original'),
                                    'traduction': ed.texte_courant(i)}
                                   for i, en in enumerate(ed.entrees) if en['sec'] == 'textes'],
                        'choix': [{'id': en['e'].get('id'), 'original': en['e'].get('original'),
                                   'traduction': ed.texte_courant(i)}
                                  for i, en in enumerate(ed.entrees) if en['sec'] == 'choix']}
            else:
                path = os.path.join(self.assets, 'misc.json')
                brut = P.lire_json(path) if os.path.exists(path) else {}
        except Erreur:
            brut = {}
        for sens, titre, texte in (('o', 'Preview Original', original), ('t', 'Preview Translation', trad)):
            if not self.titre_apercu(sens, titre):
                continue
            if sens == 't' and trad is None:
                self.message_apercu('Invalid JSON writing in "traduction" (quote: \\", '
                                    'line break: \\n).', ROUGE_UI)
                continue
            if sens == 't' and not trad:
                self.message_apercu('No translation for this entry.')
                continue
            try:
                noms, dp = noms_depuis(brut, sens == 'o')
                if generique:
                    pages = self.rendu.generique(texte)
                elif dialogue:
                    loc = AP._locuteur(self.var_loc.get().strip(), noms, dp)
                    pages = self.rendu.dialogue(texte, noms, loc)
                else:
                    pages = self.rendu.simple(texte, noms, i_police, note)
            except Erreur as ex:
                self.message_apercu(str(ex), ROUGE_UI)
                continue
            except Exception as ex:                      # a preview defect must never get in the way of editing
                self.message_apercu(f'Preview impossible: {ex}', ROUGE_UI)
                continue
            for im, infos in pages:
                ph = png_tk(im)
                self.images.append(ph)
                tk.Label(self.panneau, image=ph, bg=BG, bd=0).pack(anchor='w', pady=(4, 0))
                for t, c in infos:
                    self.message_apercu(t, c)

    # ---------------------------------------------------------------- long tasks
    def ouvrir_journal(self, titre):
        if self.fen_journal is None or not self.fen_journal.winfo_exists():
            f = tk.Toplevel(self.root)
            f.configure(bg=BG)
            f.geometry('900x560')
            txt = tk.Text(f, bg=PANEL, fg=FG, font=('Consolas', 10), relief='flat', wrap='none', padx=10, pady=8)
            sb = tk.Scrollbar(f, command=txt.yview)
            txt.configure(yscrollcommand=sb.set)
            sb.pack(side='right', fill='y')
            txt.pack(fill='both', expand=True)
            for tag, col in (('ok', VERT), ('att', ORANGE_UI), ('err', ROUGE_UI), ('sec', ACCENT)):
                txt.tag_configure(tag, foreground=col)
            self.fen_journal, self.txt_journal = f, txt
        self.fen_journal.title(f'{TITRE} — {titre}')
        self.txt_journal.delete('1.0', 'end')
        self.fen_journal.lift()

    def ligne_journal(self, s):
        tag = 'ok' if s.startswith('[OK]') else 'att' if s.startswith('[WARNING]') else \
            'err' if s.startswith('[ERROR]') or 'ERROR' in s[:12] else 'sec' if s.startswith('==') else None
        self.txt_journal.insert('end', s + '\n', tag)
        self.txt_journal.see('end')

    def lancer(self, titre, fn, apres=None):
        if self.tache:
            messagebox.showinfo(TITRE, 'An operation is already running.', parent=self.root)
            return
        self.ouvrir_journal(titre)
        self.btn_gen.configure(state='disabled')
        self.statut(f'{titre}...', ORANGE_UI)
        q = self.q

        def cible():
            try:
                rc = fn(lambda s: q.put(('log', s)))
            except Exception:
                q.put(('log', '[ERROR]    ' + traceback.format_exc()))
                rc = 1
            q.put(('fin', rc))
        self.tache = threading.Thread(target=cible, daemon=True)
        self.tache.start()
        self.suivre(titre, apres)

    def suivre(self, titre, apres):
        try:
            while True:
                genre, val = self.q.get_nowait()
                if genre == 'log':
                    self.ligne_journal(val)
                else:
                    self.tache = None
                    self.btn_gen.configure(state='normal')
                    self.statut(f'{titre}: ' + ('finished' if not val else 'finished with error(s)'),
                                VERT if not val else ROUGE_UI)
                    if apres:
                        apres(val)
                    return
        except queue.Empty:
            pass
        self.root.after(80, lambda: self.suivre(titre, apres))

    def generer(self):
        if self.fichier and self.modifie and not self.sauver():
            return
        xd = self.cfg.get('xdelta') or None
        ch = self.chemins_dumps()
        self.lancer('GENERATE', lambda ecrire: commandes.generer(self.dir, ecrire=ecrire, xdelta_vers=xd,
                                                                 chemins=ch),
                    apres=lambda rc: self.maj_misc())

    def chemins_dumps(self):
        """Dump paths chosen in EXTRACT FROM... (saved in the session), or None: dumps of the tool folder."""
        us1 = self.cfg.get('us1')
        if not us1 or not os.path.isfile(us1):
            return None
        ch = {'US1': us1}
        us2 = self.cfg.get('us2')
        if self.cfg.get('mode_extraction') != 'usjp' and us2 and os.path.isfile(us2):
            ch['US2'] = us2
        if self.cfg.get('mode_extraction') == 'usjp':
            jp1, jp2 = self.cfg.get('jp1'), self.cfg.get('jp2')
            if jp1 and jp2 and os.path.isfile(jp1) and os.path.isfile(jp2):
                ch.update(JP1=jp1, JP2=jp2)
        return ch

    # ---------------------------------------------------------------- onglet MISC
    def construire_misc(self, parent):
        page = tk.Frame(parent, bg=BG)
        c = tk.Frame(page, bg=BG)
        c.pack(fill='both', expand=True, padx=28, pady=14)

        def titre(t):
            tk.Label(c, text=t, bg=BG, fg=ACCENT, font=('Segoe UI', 13, 'bold'), anchor='w').pack(
                fill='x', pady=(18, 4))

        def texte(t, col=DIM):
            lb = tk.Label(c, text=t, bg=BG, fg=col, font=('Segoe UI', 10), anchor='w', justify='left',
                          wraplength=900)
            lb.pack(fill='x')
            return lb

        titre('Extraction')
        texte('Builds the reference disc in memory from your dumps (USA or Europe/PAL disc, alone or + the '
              'Japanese disc), then exports or updates the JSON files and images of ASSETS\\ (translations '
              'already entered are kept). With the Europe disc, the generated ROM keeps the PAL speed and its '
              'countdowns are corrected to run slower.')
        ligne = tk.Frame(c, bg=BG)
        ligne.pack(fill='x', pady=8)
        self.bouton(ligne, 'EXTRACT FROM...', self.dialogue_extraction).pack(side='left')
        self.lbl_ref = tk.Label(ligne, text='', bg=BG, fg=DIM, font=('Segoe UI', 10), anchor='w')
        self.lbl_ref.pack(side='left', padx=16)

        titre('Patch xdelta')
        texte('GENERATE writes the ROM in out\\ ("Dark Savior Translated.cue" + Track 1, and Track 2 '
              'only if the Japanese version was extracted). If a location is chosen below, it also creates '
              'an xdelta patch. To be applied ONLY to the original track 1 the ROM was made from '
              '("Dark Savior (USA) (Track 1).bin" or "Dark Savior (Europe) (Track 1).bin"): it then gives '
              'the translated track 1.')
        ligne = tk.Frame(c, bg=BG)
        ligne.pack(fill='x', pady=8)
        self.var_xd = tk.StringVar(value=self.cfg.get('xdelta', ''))
        e = tk.Entry(ligne, textvariable=self.var_xd, state='readonly', readonlybackground=PANEL, fg=FG,
                     relief='flat', font=('Segoe UI', 10), width=70)
        e.pack(side='left', ipady=6)
        self.bouton(ligne, 'Browse', self.choisir_xdelta).pack(side='left', padx=8)
        self.bouton(ligne, 'Clear', self.effacer_xdelta, font=('Segoe UI', 10)).pack(side='left')
        ligne = tk.Frame(c, bg=BG)
        ligne.pack(fill='x', pady=4)
        self.bouton(ligne, 'CREATE XDELTA NOW', self.xdelta_seul).pack(side='left')
        texte('Uses the ROM already in out\\ (without generating again).')
        titre('Compatibility')
        texte('A patch made from the USA disc only applies to the USA track 1, one made from the European '
              'disc (PAL) only to the European track 1. The resulting file is used with the cue "Dark Savior '
              'Translated.cue" (and the Japanese Track 2 if it was extracted).', ORANGE_UI)
        titre('Folders')
        ligne = tk.Frame(c, bg=BG)
        ligne.pack(fill='x', pady=4)
        self.bouton(ligne, 'Open dstrad folder', self.ouvrir_dossier).pack(side='left')
        self.lbl_sortie = tk.Label(ligne, text='', bg=BG, fg=DIM, font=('Segoe UI', 10), anchor='w')
        self.lbl_sortie.pack(side='left', padx=16)
        return page

    def maj_misc(self):
        ch = self.chemins_dumps()
        if ch:
            mode = R.libelle(R.mode_depuis_chemins(ch), R.famille_fichier(ch['US1']))
        else:
            try:
                mode = R.libelle(R.mode_disponible(self.dir), R.famille_fichier(R.chemins_par_defaut(self.dir)['US1']))
            except Exception:
                mode = None
        self.lbl_ref.configure(text=f'Dumps: {mode}' if mode else 'Dumps: none (use EXTRACT FROM...)')
        sortie = os.path.join(self.dir, R.OUT_DIR)
        t1 = R.t1(sortie, R.OUT_NAME)
        if os.path.exists(t1):
            t2 = os.path.exists(R.t2(sortie, R.OUT_NAME))
            self.lbl_sortie.configure(text=f'{os.path.basename(t1)}' + (' + Track 2' if t2 else ' (no Track 2)'))
        else:
            self.lbl_sortie.configure(text='no ROM generated')

    def choisir_xdelta(self):
        ini = os.path.dirname(self.cfg.get('xdelta') or '') or self.dir
        f = filedialog.asksaveasfilename(parent=self.root, title='Where to create the xdelta patch?',
                                         initialdir=ini, initialfile=NOM_XDELTA, defaultextension='.xdelta',
                                         filetypes=[('xdelta patch', '*.xdelta'), ('All files', '*.*')])
        if f:
            self.cfg['xdelta'] = os.path.normpath(f)
            self.var_xd.set(self.cfg['xdelta'])

    def effacer_xdelta(self):
        self.cfg.pop('xdelta', None)
        self.var_xd.set('')

    def xdelta_seul(self):
        dest = self.cfg.get('xdelta')
        if not dest:
            self.choisir_xdelta()
            dest = self.cfg.get('xdelta')
            if not dest:
                return
        ch = self.chemins_dumps()
        self.lancer('xdelta', lambda ecrire: commandes.creer_xdelta(self.dir, dest, ecrire, ch))

    def ouvrir_dossier(self):
        if hasattr(os, 'startfile'):
            os.startfile(self.dir)
        else:
            messagebox.showinfo(TITRE, self.dir, parent=self.root)

    # ---------------------------------------------------------------- EXTRACT FROM...
    def dialogue_extraction(self):
        if self.tache:
            messagebox.showinfo(TITRE, 'An operation is already running.', parent=self.root)
            return
        d = tk.Toplevel(self.root)
        d.title('EXTRACT FROM...')
        d.configure(bg=BG)
        d.transient(self.root)
        d.resizable(False, False)
        v_mode = tk.StringVar(value=self.cfg.get('mode_extraction') or ('usjp' if os.path.exists(os.path.join(self.dir, R.JP1)) else 'us'))
        champs = {}

        def ligne(cle, label, defaut):
            f = tk.Frame(d, bg=BG)
            f.pack(fill='x', padx=18, pady=3)
            tk.Label(f, text=label, bg=BG, fg=FG, width=18, anchor='w', font=('Segoe UI', 10)).pack(side='left')
            v = tk.StringVar(value=self.cfg.get(cle) or defaut)
            tk.Entry(f, textvariable=v, bg=PANEL, fg=FG, insertbackground=FG, relief='flat', width=62,
                     font=('Segoe UI', 9)).pack(side='left', ipady=4)

            def parcourir():
                p = filedialog.askopenfilename(parent=d, title=label, initialdir=os.path.dirname(v.get()) or self.dir,
                                               filetypes=[('BIN', '*.bin'), ('All files', '*.*')])
                if p:
                    v.set(os.path.normpath(p))
            self.bouton(f, '...', parcourir, font=('Segoe UI', 9)).pack(side='left', padx=6)
            champs[cle] = (v, f)

        def defaut(nom):
            p = R.chemins_par_defaut(self.dir)[nom] if nom in ('US1', 'US2') else os.path.join(self.dir, nom)
            return p if os.path.exists(p) else ''
        tk.Label(d, text='Extract from:', bg=BG, fg=ACCENT, font=('Segoe UI', 12, 'bold')).pack(
            anchor='w', padx=18, pady=(14, 4))
        for val, t in (('us', 'the USA or Europe (PAL) BIN only (Track 1)'),
                       ('usjp', 'the USA or Europe (PAL) BIN + the JP BIN (Track 1 and Track 2): uncensored')):
            tk.Radiobutton(d, text=t, variable=v_mode, value=val, bg=BG, fg=FG, selectcolor=PANEL,
                           activebackground=BG, activeforeground=FG, font=('Segoe UI', 10),
                           command=lambda: maj()).pack(anchor='w', padx=24)
        ligne('us1', 'USA / PAL Track 1', defaut('US1'))
        ligne('us2', 'USA / PAL Track 2', defaut('US2'))
        ligne('jp1', 'JP Track 1', defaut(R.JP1))
        ligne('jp2', 'JP Track 2', defaut(R.JP2))

        def maj():
            for cle in ('jp1', 'jp2'):
                champs[cle][1].pack_forget() if v_mode.get() == 'us' else champs[cle][1].pack(
                    fill='x', padx=18, pady=3)
            champs['us2'][1].pack_forget() if v_mode.get() == 'usjp' else champs['us2'][1].pack(
                fill='x', padx=18, pady=3, after=champs['us1'][1])
        maj()

        def lancer():
            us = champs['us1'][0].get().strip()
            if not os.path.isfile(us):
                messagebox.showerror(TITRE, 'Choose the USA or Europe BIN (Track 1).', parent=d)
                return
            if R.famille_fichier(us) not in ('us', 'eu'):
                messagebox.showerror(TITRE, 'Track 1: the USA or the European disc is expected.', parent=d)
                return
            ch = {'US1': us}
            if v_mode.get() == 'usjp':
                jp1, jp2 = champs['jp1'][0].get().strip(), champs['jp2'][0].get().strip()
                if not (os.path.isfile(jp1) and os.path.isfile(jp2)):
                    messagebox.showerror(TITRE, 'Choose both Japanese tracks.', parent=d)
                    return
                ch.update(JP1=jp1, JP2=jp2)
            else:
                us2 = champs['us2'][0].get().strip()
                if us2 and not os.path.isfile(us2):
                    messagebox.showerror(TITRE, 'Track 2 not found (leave it empty for no audio track).', parent=d)
                    return
                if us2:
                    ch['US2'] = us2
            self.cfg.update(mode_extraction=v_mode.get(), us1=us, us2=ch.get('US2', ''),
                            jp1=ch.get('JP1', ''), jp2=ch.get('JP2', ''))
            d.destroy()
            if self.fichier and self.modifie and not self.sauver():
                return
            self.lancer('EXTRACT', lambda ecrire: commandes.extraire(self.dir, ecrire, ch),
                        apres=self.apres_extraction)
        f = tk.Frame(d, bg=BG)
        f.pack(fill='x', padx=18, pady=14, side='bottom')     # at the bottom: the order of the rows no longer moves
        self.bouton(f, 'EXTRACT', lancer, fond='#7cc46a', fg='#10210b').pack(side='right')
        self.bouton(f, 'Cancel', d.destroy, font=('Segoe UI', 10)).pack(side='right', padx=8)
        d.grab_set()

    def apres_extraction(self, rc):
        self.maj_misc()
        self.remplir_liste()
        ancien = self.fichier
        if self.liste and (ancien not in self.liste):
            self.fichier = None
            self.ouvrir(self.liste[0])
        elif ancien:
            self.ouvrir(ancien, self.cfg.get('entrees', {}).get(ancien))
        elif self.liste:
            self.ouvrir(self.liste[0])


def main(racine):
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        app = App(racine)
        app.root.mainloop()
    except Exception:
        err = traceback.format_exc()
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(TITRE, 'Startup error:\n\n' + err)
        except Exception:
            print(err)
        return 1
    return 0
