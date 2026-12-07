"""FONTS tab of the interface: shows the sheet of each game font, lets you give a letter to a free slot
(charset.json) and replace a glyph with a PNG, without editing any file by hand.
All the logic is in charset.py / polices.py; this module only draws the window."""
import base64
import io
import os
import tkinter as tk
from tkinter import filedialog, messagebox

from . import charset as CS
from . import polices as PO
from . import reference as R
from . import textes as T
from .projet import Erreur

ZOOM_FEUILLE = 4                         # same pixel scale for every font
ZOOM_CASE = 10                           # zoom of the selected glyph
ZOOM_FEUILLE_SOUNDTEST = 3               # Sound Test sheet (16x16 glyphs): half the zoom
ZOOM_FEUILLE_GRANDE = 2                  # End Credits sheet (24x24 glyphs, 16 rows)
HAUTEUR_TOILE = 560                      # beyond: the sheet scrolls (mouse wheel or scroll bar)


def _photo(img):
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


def _fond(im, couleur=(54, 56, 60)):
    """RGBA sheet -> RGB on a gray background (transparent pixels visible)."""
    from PIL import Image
    f = Image.new('RGB', im.size, couleur)
    f.paste(im, mask=im.getchannel('A'))
    return f


class PageFonts(tk.Frame):
    def __init__(self, parent, app):
        from . import gui as G
        self.G, self.app = G, app
        super().__init__(parent, bg=G.BG)
        self.pol = PO.POLICES[0]
        self.code = None
        self.im = None
        self.photo = self.photo_case = None
        self.zoom = self.zoom_actuel = ZOOM_FEUILLE
        self.var_police = tk.StringVar(value=self.pol.titre)
        self.var_char, self.var_base = tk.StringVar(), tk.StringVar()
        self.var_fonts = {f: tk.BooleanVar() for f in CS.TOUTES}
        self._construire()

    # ------------------------------------------------------------------ layout
    def _construire(self):
        G = self.G
        haut = tk.Frame(self, bg=G.BG)
        haut.pack(fill='x', padx=18, pady=(8, 4))
        tk.Label(haut, text='Font:', bg=G.BG, fg=G.FG, font=('Segoe UI', 10)).pack(side='left')
        from tkinter import ttk
        self.combo = ttk.Combobox(haut, textvariable=self.var_police, state='readonly', width=22,
                                  values=[p.titre for p in PO.POLICES], font=('Segoe UI', 10))
        self.combo.pack(side='left', padx=8)
        self.combo.current(0)
        self.combo.bind('<<ComboboxSelected>>', lambda e: self.changer_police())
        self.lbl_info = tk.Label(haut, text='', bg=G.BG, fg=G.DIM, font=('Segoe UI', 10), anchor='w')
        self.lbl_info.pack(side='left', padx=12)

        corps = tk.Frame(self, bg=G.BG)
        corps.pack(fill='both', expand=True, padx=18, pady=4)
        droite = tk.Frame(corps, bg=G.BG, width=330)
        droite.pack(side='right', fill='y', padx=(10, 0))
        droite.pack_propagate(False)
        gauche = tk.Frame(corps, bg=G.BG)
        gauche.pack(side='left', fill='both', expand=True, anchor='nw')
        cadre_toile = tk.Frame(gauche, bg=G.BG)
        cadre_toile.pack(side='top', anchor='nw')
        self.toile = tk.Canvas(cadre_toile, bg=G.PANEL, highlightthickness=0, cursor='hand2', width=10, height=10)
        self.defil = tk.Scrollbar(cadre_toile, orient='vertical', command=self.toile.yview)
        self.toile.configure(yscrollcommand=self.defil.set)
        self.toile.pack(side='left', anchor='nw')
        self.toile.bind('<Button-1>', self.clic)
        self.toile.bind('<MouseWheel>', self.molette)
        self.toile.bind('<Button-4>', lambda e: self.toile.yview_scroll(-3, 'units'))
        self.toile.bind('<Button-5>', lambda e: self.toile.yview_scroll(3, 'units'))
        self.legende = tk.Canvas(gauche, bg=G.BG, highlightthickness=0, height=26)

        self.lbl_case = tk.Label(droite, text='Click a cell', bg=G.BG, fg=G.ACCENT,
                                 font=('Segoe UI', 13, 'bold'), anchor='w')
        self.lbl_case.pack(fill='x')
        self.cadre_edit = tk.Frame(droite, bg=G.BG)         # shown only when a cell is selected
        self.vue = tk.Label(self.cadre_edit, bg=G.PANEL)
        self.vue.pack(fill='x', pady=6)
        self.cadre_slot = tk.Frame(self.cadre_edit, bg=G.BG)
        lg = tk.Frame(self.cadre_slot, bg=G.BG)
        lg.pack(fill='x', pady=2)
        tk.Label(lg, text='Letter', bg=G.BG, fg=G.FG, font=('Segoe UI', 10)).pack(side='left')
        tk.Entry(lg, textvariable=self.var_char, width=3, bg=G.PANEL, fg=G.FG, insertbackground=G.FG,
                 relief='flat', font=('Segoe UI', 12)).pack(side='left', ipady=3, padx=(6, 10))
        tk.Label(lg, text='Base', bg=G.BG, fg=G.FG, font=('Segoe UI', 10)).pack(side='left')
        tk.Entry(lg, textvariable=self.var_base, width=3, bg=G.PANEL, fg=G.FG, insertbackground=G.FG,
                 relief='flat', font=('Segoe UI', 12)).pack(side='left', ipady=3, padx=(6, 8))
        bc = self.app.bouton(lg, 'Copy to Cell', self.copier_base, font=('Segoe UI', 10))
        bc.configure(padx=10, pady=4)
        bc.pack(side='left')
        self.cases_fonts = {}
        lf = tk.Frame(self.cadre_slot, bg=G.BG)
        lf.pack(fill='x', pady=2)
        for f in CS.TOUTES:
            c = tk.Checkbutton(lf, text=f, variable=self.var_fonts[f], bg=G.BG, fg=G.FG, selectcolor=G.PANEL,
                               activebackground=G.BG, activeforeground=G.FG, bd=0, highlightthickness=0,
                               font=('Segoe UI', 9))
            c.pack(side='left')
            self.cases_fonts[f] = c
        self.app.bouton(self.cadre_slot, 'Save letter', self.enregistrer_slot, font=('Segoe UI', 10, 'bold')
                        ).pack(fill='x', pady=(4, 0))
        self.lbl_aide_slot = tk.Label(self.cadre_slot, text='', bg=G.BG, fg=G.DIM, font=('Segoe UI', 9),
                                      justify='left', anchor='w', wraplength=310)
        self.lbl_aide_slot.pack(fill='x')
        self.cadre_png = tk.Frame(self.cadre_edit, bg=G.BG)
        self.cadre_png.pack(fill='x', pady=(10, 0), side='bottom')
        self.app.bouton(self.cadre_png, 'Import PNG...', self.remplacer, font=('Segoe UI', 10)).pack(
            side='left', expand=True, fill='x', padx=(0, 4))
        self.app.bouton(self.cadre_png, 'Export PNG...', self.exporter, font=('Segoe UI', 10)).pack(
            side='left', expand=True, fill='x', padx=(4, 0))
        self.lbl_msg = tk.Label(droite, text='', bg=G.BG, fg=G.VERT, font=('Segoe UI', 10), justify='left',
                                anchor='w', wraplength=310)
        self.lbl_msg.pack(fill='x', pady=(10, 0))
        tk.Label(droite, bg=G.BG, fg=G.DIM, font=('Segoe UI', 9), justify='left', anchor='w', wraplength=310,
                 text='A PNG for a glyph is at most the size of a cell, 1 image pixel = 1 game pixel '
                      '(transparent = background). Width: the dark blue column marks the end of the glyph; '
                      'without blue, the real width of the PNG is used. The sheets fonts_*.png '
                      'can also be edited in any image editor. GENERATE puts the changes into the ROM. '
                      'The yellow cells are the slots the game never displays: they are the only ones that can '
                      'receive a new letter (a letter in the corner = slot in use).').pack(
            fill='x', pady=(8, 0), side='bottom')

    # ------------------------------------------------------------------ data
    def montrer(self):
        """Called when the tab is shown: reloads charset.json and the sheet."""
        try:
            CS.appliquer(self.app.assets)
        except Erreur as ex:
            self.message(str(ex), self.G.ROUGE_UI)
        self.charger()

    def message(self, texte, couleur=None):
        self.lbl_msg.configure(text=texte, fg=couleur or self.G.VERT)

    def charger(self):
        pol = self.pol
        try:
            self.im = CS.feuille(pol, self.app.assets)
        except Erreur as ex:
            self.im = None
            self.message(str(ex), self.G.ROUGE_UI)
        self.toile.delete('all')
        self.legende.pack_forget()
        if self.im is None:
            self.toile.configure(width=600, height=60)
            self.toile.create_text(20, 20, anchor='nw', fill=self.G.DIM, font=('Segoe UI', 11),
                                   text=f'{pol.png} not found: use EXTRACT FROM... (MISC tab) first.')
            self.lbl_info.configure(text='')
            self.afficher_case()
            return
        z = ZOOM_FEUILLE_GRANDE if pol.lg >= 24 else ZOOM_FEUILLE_SOUNDTEST if pol.lg == 16 else self.zoom
        self.zoom_actuel = z
        gros = _fond(self.im).resize((self.im.size[0] * z, self.im.size[1] * z), 0)
        self.photo = _photo(gros)
        haut = min(gros.size[1], HAUTEUR_TOILE)
        self.toile.configure(width=gros.size[0], height=haut, scrollregion=(0, 0, gros.size[0], gros.size[1]))
        if haut < gros.size[1]:
            self.defil.pack(side='left', fill='y')
        else:
            self.defil.pack_forget()
            self.toile.yview_moveto(0)
        self.toile.create_image(0, 0, anchor='nw', image=self.photo)
        cle = CS.FONTS.get(pol.png)
        slots = [c for c in CS.SLOTS if pol.premier <= c < pol.premier + pol.nombre
                 and cle not in CS.INTERDIT.get(c, [])] if cle else []
        for code in slots:                         # every slot is yellow; its letter if it is in use
            self.entourer(code, '#ffdc00', 1, pol.accents[code][0] if code in pol.accents else None)
        if self.code is not None:
            self.entourer(self.code, '#ffffff', 2, None)
        libres = [c for c in slots if c not in pol.accents]
        if cle is None:
            self.lbl_info.configure(text=f'{pol.lg}x{pol.ht} pixels per glyph; codes {pol.premier:02X}-'
                                         f'{pol.premier + pol.nombre - 1:02X} (large, kana, small, medium); no free slot')
        else:
            self.lbl_info.configure(
                text=f'{pol.lg}x{pol.ht} pixels per glyph; {len(slots)} slots, {len(slots) - len(libres)} in use, '
                     f'{len(libres)} free' + (': ' + ' '.join('%02X' % c for c in libres) if libres else ''))
        if pol.legende:
            self.dessiner_legende()
        self.afficher_case()

    def dessiner_legende(self):
        pol = self.pol
        self.legende.pack(side='top', anchor='nw', fill='x', pady=(8, 0))
        self.legende.delete('all')
        self.legende.create_text(2, 13, anchor='w', text='Colors:', fill=self.G.FG, font=('Segoe UI', 10))
        x = 62
        for v, nom in pol.legende:
            col = PO.MARQUEUR if v < 0 else pol.couleurs.couleur(v)
            self.legende.create_rectangle(x, 5, x + 16, 21, fill='#%02x%02x%02x' % tuple(col), outline='#777777')
            t = self.legende.create_text(x + 22, 13, anchor='w', text=nom, fill=self.G.FG, font=('Segoe UI', 10))
            x = self.legende.bbox(t)[2] + 18

    def entourer(self, code, couleur, epaisseur, lettre):
        pol, z = self.pol, self.zoom_actuel
        x0, y0 = pol.origine(code - pol.premier)
        self.toile.create_rectangle(x0 * z, y0 * z, (x0 + pol.lg) * z, (y0 + pol.ht) * z, outline=couleur,
                                    width=epaisseur)
        if lettre:
            self.toile.create_text(x0 * z + 2, y0 * z + 1, anchor='nw', text=lettre, fill='#ffdc00',
                                   font=('Segoe UI', 9, 'bold'))

    def changer_police(self):
        self.pol = next(p for p in PO.POLICES if p.titre == self.var_police.get())
        self.code = None
        self.message('')
        self.charger()

    def clic(self, ev):
        if self.im is None:
            return
        x, y = int(self.toile.canvasx(ev.x)), int(self.toile.canvasy(ev.y))
        code = CS.case_de(self.pol, x // self.zoom_actuel, y // self.zoom_actuel)
        if code is not None:
            self.code = code
            self.message('')
            self.charger()

    def molette(self, ev):
        if self.defil.winfo_ismapped():
            self.toile.yview_scroll(-1 if ev.delta > 0 else 1, 'units')

    def afficher_case(self):
        pol, code = self.pol, self.code
        if code is None or self.im is None:
            self.lbl_case.configure(text='Click a cell')
            self.cadre_edit.pack_forget()
            return
        px, w = CS.lire_case(pol, self.im, code)
        cle = CS.FONTS.get(pol.png)
        if cle is None:
            nom = '%s (%s)' % (T.GEN_CAR[code][1], T.GEN_CAR[code][0].lower()) if code in T.GEN_CAR else (
                '%s (song title)' % 'TRUEMOIS'[code - 0x67] if 0x67 <= code <= 0x6E else 'kana')
        else:
            nom = pol.accents[code][0] if code in pol.accents else (
                CS.S.CHARS.get(code, '') if 0x20 <= code < 0x7F else '')
        self.lbl_case.configure(text=f'Cell {code:02X}   {nom}   width {w}')
        self.photo_case = _photo(_fond(CS.image_case(pol, self.im, code, ZOOM_CASE)))
        self.vue.configure(image=self.photo_case)
        self.cadre_edit.pack(fill='both', expand=True)
        if cle is not None and code in CS.ORIGINAL:
            try:
                s = CS.lire(self.app.assets)[code]
            except Erreur:
                s = {'char': '', 'base': '', 'fonts': CS.fonts_possibles(code)}
            self.var_char.set(s['char'])
            self.var_base.set(s['base'])
            for f in CS.TOUTES:
                self.var_fonts[f].set(f in s['fonts'])
                self.cases_fonts[f].configure(state='disabled' if f in CS.INTERDIT.get(code, []) else 'normal')
            self.cadre_slot.pack(fill='x', after=self.vue)
            self.lbl_aide_slot.configure(
                text=f'Slot {code:02X}: the game symbol "{CS.ORIGINAL[code]}" is never displayed'
                     + (' (except ">>" in the Sound Test)' if code == 0x3E else '')
                     + '. Empty letter = slot unused.')
        else:
            self.cadre_slot.pack_forget()

    # ------------------------------------------------------------------ actions
    def enregistrer_slot(self):
        if self.code is None:
            return
        fonts = [f for f in CS.TOUTES if self.var_fonts[f].get()]
        try:
            CS.assigner(self.app.assets, self.code, self.var_char.get().strip(), self.var_base.get().strip(),
                        fonts)
        except Erreur as ex:
            self.message(str(ex), self.G.ROUGE_UI)
            return
        self.message(f'Slot {self.code:02X} saved in charset.json. Now draw the glyph (Import PNG, or '
                     f'Copy to Cell then edit the sheet), then GENERATE.')
        self.charger()

    def _agir(self, fn, ok):
        if self.code is None or self.im is None:
            return
        try:
            res = fn()
        except Erreur as ex:
            self.message(str(ex), self.G.ROUGE_UI)
            return
        except OSError as ex:
            self.message(f'File error: {ex}', self.G.ROUGE_UI)
            return
        self.charger()
        self.message(ok(res))

    def remplacer(self):
        if self.code is None:
            return
        src = filedialog.askopenfilename(title='PNG of the glyph', filetypes=[('PNG image', '*.png')])
        if not src:
            return
        self._agir(lambda: CS.remplacer_case(self.pol, self.app.assets, self.code, src),
                   lambda w: f'Glyph {self.code:02X} replaced, width {w}. GENERATE to put it in the ROM.')

    def copier_base(self):
        base = self.var_base.get().strip() if self.code in CS.ORIGINAL else ''
        c = CS.BASE.get(base)
        if c is None or not self.pol.premier <= c < self.pol.premier + self.pol.nombre:
            self.message('Type a base letter of the game font (one character) first.', self.G.ORANGE_UI)
            return
        us1 = (self.app.chemins_dumps() or {}).get('US1') or R.chemins_par_defaut(self.app.dir)['US1']
        if not os.path.isfile(us1):
            self.message(f'Original USA or Europe dump not found: {us1}', self.G.ROUGE_UI)
            return
        self._agir(lambda: CS.copier_case(self.pol, self.app.assets, base, self.code, us1),
                   lambda w: f'Cell {self.code:02X} reset to the original "{base}" of the game (width {w}): '
                             f'edit it in the sheet.')

    def exporter(self):
        if self.code is None:
            return
        dest = filedialog.asksaveasfilename(title='Save the glyph as PNG', defaultextension='.png',
                                            initialfile=f'glyph_{self.code:02X}.png',
                                            filetypes=[('PNG image', '*.png')])
        if not dest:
            return
        self._agir(lambda: CS.exporter_case(self.pol, self.app.assets, self.code, dest),
                   lambda _: f'Glyph exported to {dest}.')
