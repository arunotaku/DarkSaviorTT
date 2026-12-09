"""Text sources of the game, with a common interface.

A source corresponds to one or more project JSON files and to a text table of the game:

    lire_reference(rom)          decodes the original texts
    exporter(projet, journal)    creates / updates the JSON files, keeping the translations entered
    charger(projet, journal)     reads the JSON files and converts the translations (problems -> log)
    preparer(rom, mem, journal)  builds the binary data and asks for their placement

Texts are represented internally by lists of game codes; each source has its own
text <-> codes conversion, specific to the font that displays them.

  Dialogues        script/PROGRAM.5xx.json   4 banks, contextual Huffman
  Misc             misc.json                 names, items, menus (10-bit table of PROGRAM.004)
                                             + "choix": Yes / No / ":" of the dialogues
  Menu principal   main_menu.json            PROGRAM.506
  Sound Test       sound_test.json           PROGRAM.439
  Mini-game        mini_game.json            PROGRAM.495 (hidden mini-game)
  End credits      script/PROGRAM.505.json   PROGRAM.505 (staff roll, all Parallels)
"""
import os
import re
import struct
import unicodedata

from . import memoire as M
from . import projet as P
from . import socle as S
from .projet import Erreur, octets


class SourceTexte:
    titre = '?'
    json = None                 # JSON file (relative to the project)
    cle = 'textes'

    def __init__(self):
        self.charge = False     # JSON read and valid
        self.present = False    # JSON present

    def chemin(self, projet):
        return P.chemin(projet, self.json)

    def _lire(self, projet, nom=None):
        """Entries of the JSON, or None if it is missing. Raises Erreur if it is invalid."""
        nom = nom or self.json
        path = P.chemin(projet, nom)
        if not os.path.exists(path):
            return None
        return P.entrees(P.lire_json(path), self.cle, nom)

    def _verifier_nombre(self, liste, n, nom=None):
        if len(liste) != n:
            raise Erreur(f'{nom or self.json}: {len(liste)} texts instead of {n} in the game '
                         f'(an entry was deleted or added?)')

    @staticmethod
    def _convertir(liste, originaux, depuis_texte, nom, journal, par_id=False):
        """Converts the translations. Entry in error -> WARNING, original text kept.
        par_id: the entry targets originaux[id] (otherwise: its position in the list)."""
        res, n = list(originaux), 0
        for k, e in enumerate(liste):
            t = P.traduction(e)
            if t is None:
                continue
            i = e['id'] if par_id else k
            if par_id and (not isinstance(i, int) or not 0 <= i < len(res)):
                raise Erreur(f'{nom}: invalid id {i!r} (from 0 to {len(res) - 1})')
            try:
                res[i] = depuis_texte(t); n += 1
            except ValueError as ex:
                journal.attention(f'{nom} #{e["id"]}: {ex} — text left in English')
        return res, n


def _note_modifiee(e):
    note = e.get('note', '')
    return note if note.startswith('[ORIGINAL CHANGED]') else ('[ORIGINAL CHANGED] ' + note).strip()


# ============================================================================
# Dialogues : PROGRAM.507 / 508 / 509 / 517
# ============================================================================
# Bank loaded in RAM at 0x2B9000. 32-bit word at 4: address of the text zone, which starts with
# an index (2 bytes of size, then a 16-bit offset every 256 messages), followed by the compressed
# messages. The trees are in PROGRAM.004 (4 pointers in the code). If the text grows, the data
# that follows in the bank (images, tables...) is shifted by multiples of 16 (DMA alignment)
# and their 32-bit pointers fixed. PROGRAM.004 contains a copy of PROGRAM.517 (at 0x27000).
# Shared translations: an identical message in several banks only needs to be translated
# once (the first translation found, in bank order, is reused elsewhere).

LITTERAUX_ARBRES = [0x1A3C, 0x2A6C, 0x2AD4, 0x2B50]
COPIE_517 = 0x27000


class Banque:
    def __init__(self, raw, trees):
        self.raw = bytes(raw)
        self.text_ptr = struct.unpack('>I', raw[4:8])[0] - M.RAM_BANQUE
        hn = struct.unpack('>H', raw[self.text_ptr:self.text_ptr + 2])[0]
        self.index_size = hn
        p = self.text_ptr + hn
        self.messages = []
        while True:
            m, L = S.decode_message(raw, p, trees)
            if m is None:
                break
            self.messages.append(m); p += L + 1
        self.text_end = p
        self.used_end = len(self.raw.rstrip(b'\x00'))     # after that: zero padding

    def reconstruire(self, encodes):
        """encodes: compressed messages. Returns (file, offset). ValueError(overflow) if too full."""
        blob = bytearray()
        idx = []
        for i, m in enumerate(encodes):
            if i and i % 256 == 0:
                idx.append(len(blob))
            blob += m
        hn = 2 + 2 * len(idx)
        if hn != self.index_size:
            raise Erreur("The number of messages has changed (not supported)")
        new_text = struct.pack('>H', hn) + b''.join(struct.pack('>H', o + hn) for o in idx) + blob
        old_len = self.text_end - self.text_ptr
        new_text += b'\x00' * ((old_len - len(new_text)) % 16)
        delta = len(new_text) - old_len
        raw = self.raw
        out = bytearray(raw[:self.text_ptr] + new_text + raw[self.text_end:self.used_end])
        if len(out) > len(raw):
            raise ValueError(len(out) - len(raw))
        out += b'\x00' * (len(raw) - len(out))
        if delta:
            lo, hi = M.RAM_BANQUE + self.text_end, M.RAM_BANQUE + self.used_end
            t0, t1 = self.text_ptr, self.text_ptr + len(new_text)
            for i in range(0, len(out) - 3, 4):
                if t0 <= i < t1:
                    continue
                v = struct.unpack_from('>I', out, i)[0]
                if lo <= v <= hi:
                    struct.pack_into('>I', out, i, v + delta)
        return bytes(out), delta


class Dialogues(SourceTexte):
    titre = 'Dialogues'
    cle = 'messages'

    @staticmethod
    def json_de(f):
        return os.path.join(P.SCRIPT, os.path.basename(f) + '.json')

    def lire_reference(self, rom):
        p004 = rom.original(M.P004)
        zone = M.zone_du_jeu('P004 trees')
        o = M.ici(M.P004, LITTERAUX_ARBRES[0])
        lit = struct.unpack('>I', p004[o:o + 4])[0]
        if lit != zone.ram:
            raise Erreur("This BIN is not the unmodified original USA or Europe one (Huffman table moved). "
                         "Use the original BIN.")
        self.trees = S.read_trees(p004, zone.debut)
        self.banques = {f: Banque(rom.original(f), self.trees) for f in M.BANQUES}

    def exporter(self, projet, journal):
        os.makedirs(P.chemin(projet, P.SCRIPT), exist_ok=True)
        for f, bank in self.banques.items():
            path = P.chemin(projet, self.json_de(f))
            old = P.anciennes(path, 'messages')
            msgs, nnew, nchg = [], 0, 0
            for i, m in enumerate(bank.messages):
                orig = S.codes_vers_texte(m)
                e = {'id': i, 'original': orig, 'traduction': '', 'note': ''}
                if i in old:
                    e['traduction'] = old[i].get('traduction', '')
                    e['note'] = old[i].get('note', '')
                    if old[i].get('original') != orig:
                        e['note'] = _note_modifiee(e); nchg += 1
                else:
                    nnew += 1
                msgs.append(e)
            P.ecrire_json(path, {'fichier': f, 'messages': msgs})
            journal.ok(f"{self.json_de(f)}: {len(msgs)} messages (new: {nnew}, originals changed: {nchg})")

    def charger(self, projet, journal):
        listes = {}
        for f, bank in self.banques.items():
            nom = self.json_de(f)
            path = P.chemin(projet, nom)
            if not os.path.exists(path):
                raise Erreur(f'{nom}: file missing from the project (run EXTRACT FROM... again)')
            liste = P.entrees(P.lire_json(path), 'messages', nom, ('id', 'original'))
            self._verifier_nombre(liste, len(bank.messages), nom)
            listes[f] = liste
        shared = {}                                  # original -> (translation, where it was entered)
        for f in M.BANQUES:
            for e in listes[f]:
                t = P.traduction(e)
                if t and e['original'] not in shared:
                    shared[e['original']] = (t, f'{_court(f)} #{e["id"]}')
        self.messages, self.ntr, self.nshared = {}, 0, 0
        problemes = {}                               # (lieu de saisie, message) -> [copies]
        for f, bank in self.banques.items():
            res = []
            for e, m in zip(listes[f], bank.messages):
                src, lieu = P.traduction(e), f'{_court(f)} #{e["id"]}'
                saisie = lieu
                if src is None and e['original'] in shared:
                    src, saisie = shared[e['original']]; self.nshared += 1
                if src is None:
                    res.append(m); continue
                try:
                    res.append(S.texte_vers_codes(src)); self.ntr += 1
                except ValueError as ex:
                    problemes.setdefault((saisie, str(ex)), []).append(lieu)
                    res.append(m)
            self.messages[f] = res
        for (saisie, ex), lieux in problemes.items():
            autres = [l for l in lieux if l != saisie]
            journal.attention(f'{saisie}: {ex} — message left in English'
                              + (f'\n(translation also reused in: {", ".join(autres)})' if autres else ''))
        journal.ok(f'{self.ntr} messages translated'
                   + (f' ({self.nshared} reused from an identical translation in another bank)'
                      if self.nshared else ''))

    def utilise_accents(self):
        return any(c in S.ACCENT_CODES for msgs in self.messages.values() for m in msgs for c in m)

    def preparer(self, rom, mem, journal):
        tous = [m for f in M.BANQUES for m in self.messages[f]]
        trees = self.trees
        codes = S.all_codes(trees)
        if not S.encodable(tous, codes):
            trees = S.trees_from_messages(tous)
            codes = S.all_codes(trees)
            tb = S.serialize_trees(trees, 0x8000)
            journal.info(f'Huffman trees recomputed ({octets(len(tb))} bytes): the translation contains '
                         f'letter sequences absent from English')
            mem.demander(M.Bloc('Huffman trees', tb, ['P004 trees', 'end of banks'], M.ORDRE_ARBRES,
                                pointeurs=[(M.P004, M.ici(M.P004, o)) for o in LITTERAUX_ARBRES]))
        ok, plancher, trop_longs = True, 0, {}
        for f, bank in self.banques.items():
            enc = []
            for i, m in enumerate(self.messages[f]):
                try:
                    enc.append(S.encode_message(m, codes))
                except ValueError:
                    n = len(S._pack_bits(''.join(_bits(m, codes))))
                    trop_longs.setdefault((bytes(m), n), []).append(f'{_court(f)} #{i}')
                    ok = False
            if trop_longs:
                continue
            try:
                raw, delta = bank.reconstruire(enc)
            except ValueError as ex:
                journal.erreur(f'{_court(f)}: bank too full, over by {octets(ex.args[0])} '
                               f'bytes. Shorten the texts of this bank.')
                ok = False
                continue
            rom.remplacer(f, raw, self.titre)
            used = len(raw.rstrip(b'\x00'))
            plancher = max(plancher, used)
            mem.noter(f'{_court(f)}: text ({delta:+d} bytes)', used, len(raw))
        for (m, n), lieux in trop_longs.items():
            journal.erreur(f'{lieux[0]}: message too long once compressed ({n} bytes, maximum 255). '
                           f'Shorten it or split it into several pages.'
                           + (f'\n(same message in: {", ".join(lieux[1:])})' if lieux[1:] else ''))
        if ok:
            mem.zone('end of banks').plancher = plancher
            mem.miroir(M.BANQUES[3], M.P004, M.ici(M.P004, COPIE_517))
        return ok


def _court(f):
    return f.split('/')[-1]


def _bits(m, codes):
    prev = S.END
    for c in list(m) + [S.END]:
        yield codes[prev][c]
        prev = c


# ============================================================================
# Misc: names, items and menus (PROGRAM.004 table)
# ============================================================================
# Table at 0x24704 (RAM 0x2B6704), designated by 13 pointers in the code. Entries [length L in
# bytes][L bytes = 10-bit characters, MSB first], number of characters = L*8//10, terminated
# by an entry of length 0. The {06}xx code of the dialogues displays entry xx; {03} an item name.
# If the table grows (or if the main menu needs its space), it moves to the end of the banks.

POINTEURS_MISC = [0x1A4C, 0x2600, 0x26F4, 0x7DE0, 0x7F3C, 0x8800, 0x8E20, 0xA42C, 0xAF4C, 0xB0F8,
                  0xB1A0, 0xCD58, 0xDCCC]
CATEGORIES = [(0, 64, 'character / name ({NOM:xx} = id in hexadecimal)'),
              (65, 77, 'equipment'), (78, 116, 'item'), (117, 141, 'item description'),
              (142, 147, 'digit'), (148, 166, 'place'), (167, 999, 'system / save / options')]
ANCIEN_JSON_MISC = 'menus.json'          # name used until v0.16


# Choices under a dialogue ("Yes" / "No") and ":" after the name of the speaker: 3 texts
# of PROGRAM.004 at 0x25618, 16-bit characters (dialogue font), end 0xFFFF, each designated
# by a pointer in the code. 20 bytes in place; if longer, they move to the end of the banks.
CHOIX = [('Yes', 0x25618, 0x2C10, 'Choice under a dialogue (e.g. sending the report)'),
         ('No', 0x25620, 0x2C18, 'Choice under a dialogue'),
         ('Colon', 0x25626, 0x26FC, 'After the name of the speaker ("Kaiser:"). '
                                    'In French: ":" with a space before')]
ANCIENS_IDS_CHOIX = {'oui': 'Yes', 'non': 'No', 'deux_points': 'Colon'}   # old ids, still read


def id_choix(cid):
    """Id of a choice of misc.json, old ids (oui / non / deux_points) read as the current ones."""
    return ANCIENS_IDS_CHOIX.get(cid, cid)


def choix_lire(data, off):
    out = []
    while True:
        c = struct.unpack('>H', data[off:off + 2])[0]
        if c == 0xFFFF:
            return out
        out.append(c); off += 2


def choix_depuis_texte(s):
    codes = list(S.texte_vers_codes(s))
    if 0 in codes or 0x06 in codes:
        raise ValueError('no line break nor {NOM:xx} here')
    return codes


def categorie(i):
    for a, b, n in CATEGORIES:
        if a <= i <= b:
            return n
    return ''


def misc_lire_table(data, off):
    out, o = [], off
    while True:
        L = data[o]
        if L == 0:
            break
        v = int.from_bytes(data[o + 1:o + 1 + L], 'big')
        out.append([(v >> (L * 8 - 10 * (k + 1))) & 0x3FF for k in range(L * 8 // 10)])
        o += 1 + L
    return out


def misc_coder(codes):
    data = S._pack_bits(''.join(format(c, '010b') for c in codes))
    if len(data) > 255:
        raise ValueError(f'text too long ({len(codes)} characters, maximum 204)')
    return bytes([len(data)]) + data


def misc_vers_texte(codes):
    s = []
    for c in codes:
        if c == 0:
            s.append('\n')
        elif c in S.CHARS:
            s.append(S.CHARS[c])
        elif c < 0x100:
            s.append('{%02X}' % c)
        else:
            s.append('{%03X}' % c)
    return ''.join(s)


_TOK_MISC = re.compile(r'\{([0-9A-Fa-f]{2,3})\}|(\n)|(.)', re.S)


def misc_depuis_texte(s):
    out = []
    for m in _TOK_MISC.finditer(s):
        hx, nl, ch = m.groups()
        if hx:
            out.append(int(hx, 16))
        elif nl:
            out.append(0)
        else:
            if ch not in S.REV:
                raise ValueError(f'Character missing from the font: {ch!r}')
            out.append(S.REV[ch])
    return out


class Misc(SourceTexte):
    titre = 'Names, items and menus (misc.json)'
    json = 'misc.json'

    def lire_reference(self, rom):
        self.zone = M.zone_du_jeu('P004 names table')
        p004 = rom.original(M.P004)
        self.originaux = misc_lire_table(p004, self.zone.debut)
        self.choix_orig = [choix_lire(p004, M.ici(M.P004, o)) for _, o, _, _ in CHOIX]

    def exporter(self, projet, journal):
        path = self.chemin(projet)
        ancien = P.chemin(projet, ANCIEN_JSON_MISC)
        if not os.path.exists(path) and os.path.exists(ancien):
            os.replace(ancien, path)
            journal.ok(f'{ANCIEN_JSON_MISC} renamed to {self.json}')
        old = {}
        if os.path.exists(path):
            old = P.anciennes(path, 'textes')
        else:
            # take over the translations entered in noms.json (very old version)
            npath = P.chemin(projet, 'noms.json')
            if os.path.exists(npath):
                for k, v in P.lire_json(npath).items():
                    if v.get('traduction'):
                        old[int(k, 16)] = {'traduction': v['traduction'], 'note': '', 'original': None}
        out = []
        for i, codes in enumerate(self.originaux):
            orig = misc_vers_texte(codes)
            e = {'id': i, 'nom_code': '{NOM:%02X}' % i if i < 0x100 else '', 'categorie': categorie(i),
                 'original': orig, 'traduction': '', 'note': ''}
            if i in old:
                e['traduction'] = old[i].get('traduction', ''); e['note'] = old[i].get('note', '')
                if old[i].get('original') not in (None, orig):
                    e['note'] = _note_modifiee(e)
            out.append(e)
        old_choix = {}
        if os.path.exists(path):
            data = P.lire_json(path)
            if 'choix' in data:
                old_choix = {id_choix(e['id']): e for e in P.entrees(data, 'choix', self.json)}
        choix = []
        for (cid, _, _, note), codes in zip(CHOIX, self.choix_orig):
            orig = S.codes_vers_texte(bytes(codes))
            e = {'id': cid, 'original': orig, 'traduction': '', 'note': note}
            if cid in old_choix:
                e['traduction'] = old_choix[cid].get('traduction', ''); e['note'] = old_choix[cid].get('note', note)
            choix.append(e)
        P.ecrire_json(path, {'fichier': 'D_SAVIOR/PROGRAM.004 (names and menus table)', 'textes': out,
                             'choix': choix})
        journal.ok(f'{self.json}: {len(out)} texts, {len(choix)} choices (Yes / No / ":")')

    def charger(self, projet, journal):
        nom = self.json
        liste = self._lire(projet)
        if liste is None and os.path.exists(P.chemin(projet, ANCIEN_JSON_MISC)):
            nom = ANCIEN_JSON_MISC
            liste = self._lire(projet, nom)
            journal.info(f'{ANCIEN_JSON_MISC} read (old name: EXTRACT will rename it to {self.json})')
        self.present = liste is not None
        self.choix = list(self.choix_orig)
        if liste is None:
            self.entrees, self.ntr = list(self.originaux), 0
            journal.info(f'{self.json} missing: original texts')
            return
        self._verifier_nombre(liste, len(self.originaux), nom)
        self.entrees, self.ntr = self._convertir(liste, self.originaux, misc_depuis_texte, nom, journal)
        journal.ok(f'{self.ntr} texts translated')
        data = P.lire_json(P.chemin(projet, nom))
        if 'choix' not in data:
            journal.info(f'{nom}: no "choix" list (Yes / No): run EXTRACT FROM... again to add it')
            return
        ids = [c[0] for c in CHOIX]
        n = 0
        for e in P.entrees(data, 'choix', nom):
            t = P.traduction(e)
            if t is None:
                continue
            cid = id_choix(e['id'])
            if cid not in ids:
                raise Erreur(f'{nom}: unknown choice "{e["id"]}" (expected: {", ".join(ids)})')
            try:
                self.choix[ids.index(cid)] = choix_depuis_texte(t); n += 1
            except ValueError as ex:
                journal.attention(f'{nom} choice "{e["id"]}": {ex} — text left in English')
        journal.ok(f'{n} choices translated (Yes / No / ":")')

    def preparer(self, rom, mem, journal):
        blob = bytearray()
        for i, e in enumerate(self.entrees):
            try:
                blob += misc_coder(e)
            except ValueError as ex:
                journal.erreur(f'{self.json} #{i} : {ex}')
                return False
        blob += b'\x00'
        mem.demander(M.Bloc('misc table', blob, ['P004 names table', 'end of banks'], M.ORDRE_NOMS,
                            pointeurs=[(M.P004, M.ici(M.P004, o)) for o in POINTEURS_MISC]))
        return self._preparer_choix(rom, mem)

    def _preparer_choix(self, rom, mem):
        p004 = rom.original(M.P004)
        zone = M.zone_du_jeu('P004 yes/no')
        blob, pos = bytearray(), []
        for (cid, off, ptr, _), codes in zip(CHOIX, self.choix):
            off, ptr = M.ici(M.P004, off), M.ici(M.P004, ptr)
            attendu = zone.ram + off - zone.debut
            if struct.unpack('>I', p004[ptr:ptr + 4])[0] != attendu:
                raise Erreur(f'Choice "{cid}": unexpected pointer in PROGRAM.004 at {ptr:#x}')
            pos.append(len(blob))
            blob += b''.join(struct.pack('>H', c) for c in codes) + b'\xff\xff'

        def pointeurs(ram, rom_):
            for (_, _, ptr, _), p in zip(CHOIX[1:], pos[1:]):
                rom_.ecrire(M.P004, M.ici(M.P004, ptr), struct.pack('>I', ram + p), 'pointeurs')
        mem.demander(M.Bloc('Yes / No choices', blob, ['P004 yes/no', 'end of banks'],
                            pointeurs=[(M.P004, M.ici(M.P004, CHOIX[0][2]))], apres=pointeurs))
        return True


# ============================================================================
# Menu principal / choix de sauvegarde : PROGRAM.506
# ============================================================================
# Loaded at 0x06030000. Table at 0x24CD4 (single pointer in the code, at 0x3C74): entries
# [length in bytes, 16 bits][16-bit characters][0x0000], terminated by 0xFFFF. The zone that follows
# (0x25410) is used by the code. If the translation is longer, the table moves into PROGRAM.004 in
# place of the misc table (itself moved to the end of the banks).

FICHIER_506 = 'D_SAVIOR/PROGRAM.506'
POINTEUR_506 = 0x3C74
ROMAIN = {0x7F: '{I}', 0x80: '{II}', 0x81: '{III}', 0x82: '{IV}', 0x83: '{V}'}
ROMAIN_REV = {v: k for k, v in ROMAIN.items()}


def mp_lire(data, start):
    out, o = [], start
    while True:
        L = struct.unpack('>H', data[o:o + 2])[0]
        if L == 0xFFFF:
            break
        out.append(list(struct.unpack('>%dH' % (L // 2), data[o + 2:o + 2 + L])))
        o += 2 + L + 2
    return out


def mp_construire(entries):
    return b''.join(struct.pack('>H', 2 * len(e)) + struct.pack('>%dH' % len(e), *e) + b'\x00\x00'
                    for e in entries) + b'\xff\xff'


def mp_vers_texte(codes):
    s = []
    for c in codes:
        if c in ROMAIN: s.append(ROMAIN[c])
        elif c == 0: s.append('\n')
        elif c in S.ACCENT_CODES: s.append('{%02X}' % c)      # not an accent here
        elif c in S.CHARS: s.append(S.CHARS[c])
        else: s.append('{%02X}' % c)
    return ''.join(s)


_TOK_MP = re.compile(r'(\{I{1,3}\}|\{IV\}|\{V\})|\{([0-9A-Fa-f]{2})\}|(\n)|(.)', re.S)


def mp_depuis_texte(s):
    out = []
    for m in _TOK_MP.finditer(s):
        rom, hx, nl, ch = m.groups()
        if rom: out.append(ROMAIN_REV[rom])
        elif hx: out.append(int(hx, 16))
        elif nl: out.append(0)
        else:
            if ch not in S.REV or ch in S.MP_REFUSES:   # missing from the main menu font
                raise ValueError(f'Character missing from the font: {ch!r}')
            out.append(S.REV[ch])
    return out


class MenuPrincipal(SourceTexte):
    titre = 'Main menu'
    json = 'main_menu.json'

    def lire_reference(self, rom):
        self.zone = M.zone_du_jeu('506 main menu')
        self.originaux = mp_lire(rom.original(FICHIER_506), self.zone.debut)

    def exporter(self, projet, journal):
        path = self.chemin(projet)
        old = P.anciennes(path, 'textes')
        out = []
        for i, codes in enumerate(self.originaux):
            orig = mp_vers_texte(codes)
            e = {'id': i, 'original': orig, 'traduction': old.get(i, {}).get('traduction', ''),
                 'note': old.get(i, {}).get('note', '')}
            if i in old and old[i].get('original') != orig:
                e['note'] = _note_modifiee(e)
            out.append(e)
        P.ecrire_json(path, {'fichier': FICHIER_506 + ' (main menu / saves)',
                             'place': f'{self.zone.capacite} bytes, 2 per character + 4 per text',
                             'textes': out})
        journal.ok(f'{self.json}: {len(out)} texts')

    def charger(self, projet, journal):
        liste = self._lire(projet)
        self.present = liste is not None
        if liste is None:
            journal.info(f'{self.json} missing: main menu unchanged')
            return
        self._verifier_nombre(liste, len(self.originaux))
        self.entrees, self.ntr = self._convertir(liste, self.originaux, mp_depuis_texte, self.json, journal,
                                                 par_id=True)
        journal.ok(f'{self.ntr} texts translated')

    def preparer(self, rom, mem, journal):
        if self.present:
            mem.demander(M.Bloc('main menu', mp_construire(self.entrees),
                                ['506 main menu', 'P004 names table'], M.ORDRE_MENU_PRINCIPAL,
                                pointeurs=[(FICHIER_506, M.ici(FICHIER_506, POINTEUR_506))],
                                conseil='Each character costs 2 bytes and each text 4 more: shorten.'))
        return True


# ============================================================================
# Sound Test: PROGRAM.439 (loaded at 0x060A0000)
# ============================================================================
# ASCII texts terminated by 0xFF, aligned on 4 bytes, zone 0x28E44-0x29310, designated by the table
# of pointers 0x29310-0x29460 and by a literal in the code (0x748, string ">>"). The strings "0"
# to "9" are the digits of the SE counter. Accents: cells 5B-60 of its font.

FICHIER_439 = 'D_SAVIOR/PROGRAM.439'
BASE_439 = 0x060A0000
TABLE_POINTEURS_439 = (0x29310, 0x29460)
AUTRES_POINTEURS_439 = [0x748]
ACCENTS_ST = {'é': 0x5B, 'è': 0x5C, 'ê': 0x5D, 'ë': 0x5E, 'à': 0x5F, 'ç': 0x60}
ACCENTS_ST_REV = {v: k for k, v in ACCENTS_ST.items()}


def st_vers_texte(b):
    return ''.join(ACCENTS_ST_REV.get(c, chr(c)) if (0x20 <= c < 0x7F or c in ACCENTS_ST_REV)
                   else '{%02X}' % c for c in b)


def st_depuis_texte(s):
    out = bytearray()
    for m in re.finditer(r'\{([0-9A-Fa-f]{2})\}|(.)', s, re.S):
        hx, ch = m.groups()
        if hx:
            out.append(int(hx, 16))
        elif ch in ACCENTS_ST:
            out.append(ACCENTS_ST[ch])
        elif 0x20 <= ord(ch) < 0x7F and ord(ch) not in ACCENTS_ST_REV:
            out.append(ord(ch))
        else:
            raise ValueError(f'Character missing from the Sound Test font: {ch!r}')
    return bytes(out)


class SoundTest(SourceTexte):
    titre = 'Sound Test'
    json = 'sound_test.json'

    def lire_reference(self, rom):
        self.zone = M.zone_du_jeu('439 texts')
        d = rom.original(FICHIER_439)
        self.slots = []
        for o in list(range(*TABLE_POINTEURS_439, 4)) + AUTRES_POINTEURS_439:
            v = struct.unpack('>I', d[o:o + 4])[0] - BASE_439
            if self.zone.debut <= v < self.zone.fin:
                self.slots.append((o, v))
        self.cibles = sorted({v for _, v in self.slots})
        self.originaux = [d[t:d.index(b'\xff', t)] for t in self.cibles]

    def exporter(self, projet, journal):
        path = self.chemin(projet)
        old = P.anciennes(path, 'textes')
        out = [{'id': i, 'original': st_vers_texte(b), 'traduction': old.get(i, {}).get('traduction', ''),
                'note': old.get(i, {}).get('note', '')} for i, b in enumerate(self.originaux)]
        P.ecrire_json(path, {'fichier': FICHIER_439 + ' (Sound Test)', 'textes': out})
        journal.ok(f'{self.json}: {len(out)} texts')

    def charger(self, projet, journal):
        liste = self._lire(projet)
        self.present = liste is not None
        self.ntr = 0
        if liste is None:
            journal.info(f'{self.json} missing: original texts')
            return
        self._verifier_nombre(liste, len(self.originaux))
        self.entrees, self.ntr = self._convertir(liste, self.originaux, st_depuis_texte, self.json, journal,
                                                 par_id=True)
        journal.ok(f'{self.ntr} texts translated')

    def preparer(self, rom, mem, journal):
        if not self.ntr:            # nothing translated: the original zone stays as it is
            return True
        pos, blob = {}, bytearray()
        for t, s in zip(self.cibles, self.entrees):
            pos[t] = len(blob)
            blob += s + b'\xff'
            blob += bytes(-len(blob) % 4)

        def pointeurs(ram, rom_):
            for o, v in self.slots:
                rom_.ecrire(FICHIER_439, o, struct.pack('>I', ram + pos[v]), 'pointeurs')
        mem.demander(M.Bloc('Sound Test texts', blob, ['439 texts'], apres=pointeurs,
                            conseil='1 byte per character + 1 separator, rounded up to a multiple of 4: shorten.'))
        return True


# ============================================================================
# Hidden mini-game: PROGRAM.495
# ============================================================================
# Loaded at 0x060A0000. Two kinds of texts, in ASCII bytes (mini-game font, no accents):
#  - text block at 0x24110-0x24444: end 0xFF (+ a 0), 0xFE = line break, aligned on 4;
#  - small texts in the code (end 0): rewritten in place if they fit, otherwise moved into the block.
# Each text is designated by a 32-bit pointer in the code.

FICHIER_495 = 'D_SAVIOR/PROGRAM.495'
MJ_BLOC = [(0x24110, 0x137C, 'Mini-game title screen'), (0x24134, 0x1380, ''), (0x24160, 0x140C, ''),
           (0x24180, 0x2EDC, 'Best time'), (0x24188, 0x2ED0, ''), (0x24190, 0x2EEC, ''),
           (0x24198, 0x2EF8, ''), (0x241A8, 0x2678, 'End of the last level'),
           (0x241D8, 0x0F30, 'Instructions page'), (0x24404, 0x1428, ''), (0x24424, 0x1874, '')]
# (position, room in place in bytes including the final 0, pointer, note)
MJ_CODE = [(0x1774, 10, 0x187C, 'Keep the same layout (cursor: columns assumed fixed)'),
           (0x18A8, 12, 0x18F4, ''), (0x2DA8, 14, 0x2F10, 'Keep "%3d/%3d" (checkpoint counter)'),
           (0x3300, 6, 0x3370, ''), (0x3378, 8, 0x33B4, ''), (0x33BC, 12, 0x33F8, ''), (0x3400, 12, 0x3420, '')]
_SANS_ACCENT = {'œ': 'oe', 'Œ': 'OE', 'æ': 'ae', '«': '"', '»': '"', '’': "'", '‘': "'", '“': '"', '”': '"',
                '…': '...', '\u00a0': ' ', '\u202f': ' '}


def mj_vers_texte(b):
    return ''.join('\n' if c == 0xFE else chr(c) for c in b)


def mj_sans_accents(s):
    s = ''.join(_SANS_ACCENT.get(c, c) for c in s)
    return ''.join(c for c in unicodedata.normalize('NFD', s) if not unicodedata.combining(c))


def mj_depuis_texte(s, original, lignes):
    s = mj_sans_accents(s)
    for c in s:
        if c == '\n' and lignes:
            continue
        if not ' ' <= c <= '~':
            raise ValueError('line break not possible here' if c == '\n'
                             else f'Character missing from the font: {c!r}')
    if re.findall(r'%\d*d', s) != re.findall(r'%\d*d', original) or s.count('%') != original.count('%'):
        raise ValueError('keep the "%...d" codes of the original, in the same order')
    return s.replace('\n', '\xfe').encode('latin-1')


class MiniJeu(SourceTexte):
    titre = 'Hidden mini-game (mini_game.json)'
    json = 'mini_game.json'

    def lire_reference(self, rom):
        p = rom.original(FICHIER_495)
        self.zone = M.zone_du_jeu('495 texts')
        self.originaux = []
        for o, ptr, _ in MJ_BLOC:
            self.originaux.append(p[o:p.index(b'\xff', o)])
        for o, place, ptr, _ in MJ_CODE:
            self.originaux.append(p[o:p.index(b'\x00', o)])
        for o, ptr in [(o, ptr) for o, ptr, _ in MJ_BLOC] + [(o, ptr) for o, _, ptr, _ in MJ_CODE]:
            if struct.unpack('>I', p[ptr:ptr + 4])[0] != 0x060A0000 + o:
                raise Erreur(f'{FICHIER_495}: unexpected pointer at {ptr:#x} (is the reference the right one?)')
        self.notes = [n for _, _, n in MJ_BLOC] + [n for _, _, _, n in MJ_CODE]

    def exporter(self, projet, journal):
        path = self.chemin(projet)
        old = P.anciennes(path, 'textes')
        out = []
        for i, (b, note) in enumerate(zip(self.originaux, self.notes)):
            orig = mj_vers_texte(b)
            e = {'id': i, 'original': orig, 'traduction': '', 'note': note}
            if i in old:
                e['traduction'] = old[i].get('traduction', ''); e['note'] = old[i].get('note', note)
                if old[i].get('original') not in (None, orig):
                    e['note'] = _note_modifiee(e)
            out.append(e)
        P.ecrire_json(path, {'fichier': FICHIER_495 + ' (hidden mini-game)', 'textes': out})
        journal.ok(f'{self.json}: {len(out)} texts')

    def charger(self, projet, journal):
        liste = self._lire(projet)
        self.present = liste is not None
        self.entrees = list(self.originaux)
        if liste is None:
            journal.info(f'{self.json} missing: original texts (run EXTRACT FROM... to create it)')
            self.ntr = 0
            return
        self._verifier_nombre(liste, len(self.originaux))
        n, accents = 0, False
        for k, e in enumerate(liste):
            t = P.traduction(e)
            if t is None:
                continue
            orig = self.originaux[k].decode('ascii', 'replace')
            try:
                self.entrees[k] = mj_depuis_texte(t, orig, k < len(MJ_BLOC)); n += 1
                accents = accents or mj_sans_accents(t) != t
            except ValueError as ex:
                journal.attention(f'{self.json} #{e["id"]}: {ex} — text left in English')
        self.ntr = n
        journal.ok(f'{n} texts translated')
        if accents:
            journal.info('Accents removed automatically (the mini-game font has none).')

    def preparer(self, rom, mem, journal):
        blob, pos = bytearray(), []
        for b in self.entrees[:len(MJ_BLOC)]:
            pos.append(len(blob))
            blob += b + b'\xff\x00'
            blob += bytes(-len(blob) % 4)
        deplaces = []                            # (pointer, position in the block)
        for (o, place, ptr, _), b in zip(MJ_CODE, self.entrees[len(MJ_BLOC):]):
            if len(b) + 1 <= place:
                rom.ecrire(FICHIER_495, o, b + bytes(place - len(b)), self.titre)
            else:
                deplaces.append((ptr, len(blob)))
                blob += b + b'\x00'
                blob += bytes(-len(blob) % 4)
                rom.ecrire(FICHIER_495, o, bytes(place), self.titre)
                journal.info(f'"{b.decode()}": too long for its room ({place - 1} characters), '
                             f'moved into the text block')

        def pointeurs(ram, rom_):
            for (_, ptr, _), p in list(zip(MJ_BLOC, pos))[1:]:
                rom_.ecrire(FICHIER_495, ptr, struct.pack('>I', ram + p), 'pointeurs')
            for ptr, p in deplaces:
                rom_.ecrire(FICHIER_495, ptr, struct.pack('>I', ram + p), 'pointeurs')
        mem.demander(M.Bloc('mini-game texts', blob, ['495 texts'], apres=pointeurs,
                            pointeurs=[(FICHIER_495, MJ_BLOC[0][1])],
                            conseil='1 byte per character + 2 at the end, rounded up to a multiple of 4: shorten '
                                    '(especially the instructions page).'))
        return True


# ============================================================================
# End credits (staff roll): PROGRAM.505
# ============================================================================
# Loaded at 0x06090000 (script native 0x0027D916), same file for every Parallel. Lines from 0x8CB4:
# [n][n 16-bit words][0x0000], found by their number (0x06091508 walks the list): the number of lines
# must not change, and they must stay before 0xB70E (the font follows). Line 0 is not text (3 values).
# Codes: 0x0001 n = space of n pixels, 0x0002 n = n pixels back (kerning), 0x0003-0x0006 = display
# switches (no width), from 0x0007 = glyph no. (code - 7) of the 24x24 font at 0xB710 (fonts_credits.png),
# width = byte 0x1D4C9 + code, on-screen advance = width - 2 (0x06091594 measures the line).
# The font holds three alphabets (large, small italic, medium) and kana.

FICHIER_505 = 'D_SAVIOR/PROGRAM.505'
GEN_DEBUT, GEN_FIN = 0x8CB4, 0xB70E          # lines; 0xB70E: 0x0009 kept
GEN_LARGEURS = 0x1D4C9                       # + code
GEN_ECRAN = 352                              # widest original line: 340 px
GEN_PONCT = '()/:©「」,.-'
GEN_PONCT_MOYEN = "()/:©',.-"
# (tag, first code, end code, digits, A-Z then a-z, punctuation, default space in pixels)
GEN_JEUX = [('LARGE', 0x07, 0x4F, 0x07, 0x11, (0x45, GEN_PONCT), 12),
            ('SMALL', 0x6F, 0xBE, 0x6F, 0x79, (0xAD, GEN_PONCT), 8),
            ('MEDIUM', 0xBE, 0x105, 0xBE, 0xC8, (0xFC, GEN_PONCT_MOYEN), 8)]
GEN_CAR = {}                                 # code -> (alphabet, letter)
for _t, _a, _b, _ch, _l, (_p, _s), _e in GEN_JEUX:
    for _i in range(10):
        GEN_CAR[_ch + _i] = (_t, str(_i))
    for _i in range(26):
        GEN_CAR[_l + _i] = (_t, chr(65 + _i))
        GEN_CAR[_l + 26 + _i] = (_t, chr(97 + _i))
    for _i, _c in enumerate(_s):
        GEN_CAR[_p + _i] = (_t, _c)
GEN_REV = {}                                 # alphabet -> {letter: code}
for _c, (_t, _l) in GEN_CAR.items():
    GEN_REV.setdefault(_t, {})[_l] = _c
GEN_ESPACE = {t: e for t, _a, _b, _c, _l, _p, e in GEN_JEUX}
GEN_AIDE = ('One entry = one line of the credits (no line break). {LARGE}, {SMALL}, {MEDIUM}: alphabet of the '
            'letters that follow (LARGE at the start of each line); a space is the usual space of the alphabet. '
            '{+n}: space of n pixels, {-n}: n pixels back (kerning, optional). {03}-{06}: display codes of the '
            'game (keep them around the same words). {XX}: other glyph of fonts_credits.png (kana; {67}-{6E} = '
            'T R U E M O I S of the song title "TRUE MEMORIES"). '
            'Accents are replaced by the base letter (the credits font has none). Lines are centered; '
            f'the widest English line is 340 pixels, at most {GEN_ECRAN}.')


def gen_lire(data):
    """[[16-bit words of each line]] of PROGRAM.505, including line 0."""
    out, p = [], GEN_DEBUT
    while p < GEN_FIN:
        n = struct.unpack('>H', data[p:p + 2])[0]
        out.append(list(struct.unpack('>%dH' % n, data[p + 2:p + 2 + 2 * n])))
        p += 2 * n + 4
    if p != GEN_FIN or data[GEN_FIN:GEN_FIN + 2] != b'\x00\x09':
        raise Erreur(f'{FICHIER_505}: unexpected credits table (is the reference the original USA or Europe dump?)')
    return out


def gen_construire(lignes):
    return b''.join(struct.pack('>%dH' % (len(l) + 2), len(l), *l, 0) for l in lignes)


def _gen_code(c):
    return '{%02X}' % c if c < 0x100 else '{%03X}' % c


def gen_vers_texte(ws):
    out, cur, j = [], 'LARGE', 0
    while j < len(ws):
        c = ws[j]
        if c in (1, 2) and j + 1 < len(ws):
            n = ws[j + 1]
            j += 2
            out.append(' ' if c == 1 and n == GEN_ESPACE[cur] else ('{+%d}' if c == 1 else '{-%d}') % n)
            continue
        j += 1
        if c in GEN_CAR:
            t, l = GEN_CAR[c]
            if t != cur:
                out.append('{%s}' % t)
                cur = t
            out.append(l)
        else:
            out.append(_gen_code(c))
    return ''.join(out)


_TOK_GEN = re.compile(r'\{(LARGE|SMALL|MEDIUM)\}|\{\+(\d+)\}|\{-(\d+)\}|\{([0-9A-Fa-f]{2,3})\}|(.)', re.S)


def gen_depuis_texte(s):
    """JSON text -> (16-bit words, accents replaced?)."""
    out, cur, accents = [], 'LARGE', False
    for m in _TOK_GEN.finditer(s):
        tag, plus, moins, hx, ch = m.groups()
        if tag:
            cur = tag
        elif plus:
            out += [1, int(plus)]
        elif moins:
            out += [2, int(moins)]
        elif hx:
            c = int(hx, 16)
            if not 1 <= c <= 0x104:
                raise ValueError(f'unknown code {{{hx}}}')
            out.append(c)
        elif ch == ' ':
            out += [1, GEN_ESPACE[cur]]
        elif ch == '\n':
            raise ValueError('no line break: one entry = one line of the credits')
        else:
            c = GEN_REV[cur].get(ch)
            if c is None:
                base = mj_sans_accents(ch)
                c = GEN_REV[cur].get(base) if len(base) == 1 else None
                if c is None:
                    raise ValueError(f'Character missing from the {cur} alphabet of the credits: {ch!r}')
                accents = True
            out.append(c)
    if any(v > 0xFFFF for v in out):
        raise ValueError('value too large in {+n} / {-n}')
    return out, accents


def gen_largeur(ws, largeurs):
    """Width in pixels of a line (as measured by the game, 0x06091594). largeurs: {code: width}."""
    w, j = 0, 0
    while j < len(ws):
        c = ws[j]
        if c in (1, 2) and j + 1 < len(ws):
            w += ws[j + 1] if c == 1 else -ws[j + 1]
            j += 2
            continue
        if c > 6:
            w += largeurs.get(c, 0) - 2
        j += 1
    return max(0, w + 2)


class Generique(SourceTexte):
    titre = 'End credits (script/PROGRAM.505.json)'
    json = P.SCRIPT + '/PROGRAM.505.json'
    cle = 'messages'

    def lire_reference(self, rom):
        d = rom.original(FICHIER_505)
        lignes = gen_lire(d)
        self.ligne0, self.originaux = lignes[0], lignes[1:]
        self.largeurs = {c: d[GEN_LARGEURS + c] for c in range(7, 0x105)}

    def exporter(self, projet, journal):
        os.makedirs(P.chemin(projet, P.SCRIPT), exist_ok=True)
        path = self.chemin(projet)
        old = P.anciennes(path, 'messages')
        out, nchg = [], 0
        for i, ws in enumerate(self.originaux, 1):
            orig = gen_vers_texte(ws)
            e = {'id': i, 'original': orig, 'traduction': '', 'note': ''}
            if i in old:
                e['traduction'] = old[i].get('traduction', '')
                e['note'] = old[i].get('note', '')
                if old[i].get('original') not in (None, orig):
                    e['note'] = _note_modifiee(e); nchg += 1
            out.append(e)
        P.ecrire_json(path, {'fichier': FICHIER_505 + ' (end credits, all Parallels)', 'aide': GEN_AIDE,
                             'messages': out})
        journal.ok(f'{self.json}: {len(out)} lines' + (f' (originals changed: {nchg})' if nchg else ''))

    def charger(self, projet, journal):
        liste = self._lire(projet)
        self.present = liste is not None
        self.entrees, self.ntr = list(self.originaux), 0
        if liste is None:
            journal.info(f'{self.json} missing: original credits (run EXTRACT FROM... to create it)')
            return
        self._verifier_nombre(liste, len(self.originaux))
        accents = False
        for k, e in enumerate(liste):
            t = P.traduction(e)
            if t is None:
                continue
            try:
                ws, a = gen_depuis_texte(t)
                w = gen_largeur(ws, self.largeurs)
                if w > GEN_ECRAN:
                    raise ValueError(f'line {w} pixels wide, at most {GEN_ECRAN}: shorten it')
            except ValueError as ex:
                journal.attention(f'{self.json} #{e["id"]}: {ex} — line left in English')
                continue
            self.entrees[k] = ws
            self.ntr += 1
            accents = accents or a
        journal.ok(f'{self.ntr} lines translated')
        if accents:
            journal.info('Accents replaced by the base letter (the credits font has none).')

    def preparer(self, rom, mem, journal):
        if not self.ntr:
            return True
        blob = gen_construire([self.ligne0] + self.entrees)
        place = GEN_FIN - GEN_DEBUT
        if len(blob) > place:
            journal.erreur(f'{self.json}: credits too long, over by {octets(len(blob) - place)} bytes '
                           f'(2 bytes per letter, 4 per space, {{+n}} or {{-n}}, 4 per line; the English text '
                           f'fills its room). Shorten, or remove {{-n}} / {{+n}} codes (kerning, 4 bytes each, '
                           f'3,572 bytes in the original lines, mostly in the names).')
            return False
        rom.ecrire(FICHIER_505, GEN_DEBUT, blob + bytes(place - len(blob)), self.titre)
        mem.noter('PROGRAM.505: credits', len(blob), place)
        return True


def toutes():
    return [Dialogues(), Misc(), MenuPrincipal(), SoundTest(), MiniJeu(), Generique()]
