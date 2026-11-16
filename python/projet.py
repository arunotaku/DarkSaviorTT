"""Project and log: paths and JSON files of the project (clear errors: file, line, excerpt),
generation log (sections, OK / WARNING / ERROR, tables)."""
import json
import os
import re
import sys

# ============================================================================
# Journal
# ============================================================================

OK, INFO, ATTENTION, ERREUR = 'OK', '', 'WARNING', 'ERROR'
_MARQUE = {OK: '[OK]       ', INFO: '           ', ATTENTION: '[WARNING]  ', ERREUR: '[ERROR]    '}


class Erreur(Exception):
    """Blocking error, already worded for the user."""


class Journal:
    def __init__(self, ecrire=None):
        self._ecrire = ecrire or _console
        self.erreurs, self.attentions = [], []
        self.section_courante = None
        self._lignes_section = 0

    def section(self, titre):
        self.section_courante = titre
        self._ecrire('')
        self._ecrire(f'== {titre} ' + '=' * max(3, 66 - len(titre)))

    def _ligne(self, niveau, msg):
        lignes = str(msg).split('\n')
        self._ecrire(f'{_MARQUE[niveau]} {lignes[0]}')
        for suite in lignes[1:]:
            self._ecrire(' ' * 12 + suite)

    def ok(self, msg): self._ligne(OK, msg)
    def info(self, msg): self._ligne(INFO, msg)

    def attention(self, msg):
        self.attentions.append((self.section_courante, msg)); self._ligne(ATTENTION, msg)

    def erreur(self, msg):
        self.erreurs.append((self.section_courante, msg)); self._ligne(ERREUR, msg)

    def tableau(self, entetes, lignes, alignements=None):
        """Plain text table (readable in the Windows console)."""
        cols = len(entetes)
        al = alignements or ['<'] + ['>'] * (cols - 1)
        larg = [max(len(str(x)) for x in [entetes[c]] + [l[c] for l in lignes]) for c in range(cols)]

        def fmt(row):
            return '  '.join(f'{str(v):{al[c]}{larg[c]}}' for c, v in enumerate(row))
        self._ecrire('  ' + fmt(entetes))
        self._ecrire('  ' + '  '.join('-' * w for w in larg))
        for row in lignes:
            self._ecrire('  ' + fmt(row))

    @property
    def a_des_erreurs(self):
        return bool(self.erreurs)

    def bilan(self, titre):
        self._ecrire('')
        self._ecrire('=' * 70)
        e, a = len(self.erreurs), len(self.attentions)
        etat = 'ERROR' if e else ('WARNING' if a else 'OK')
        self._ecrire(f'{titre}: {etat} — {e} error(s), {a} warning(s)')
        if e:
            self._ecrire('Errors to fix:')
            for sec, m in self.erreurs:
                self._ecrire(f'  - [{sec}] ' + str(m).split('\n')[0])


def _console(s):
    print(s, flush=True)


def configurer_console():
    """UTF-8 output even when redirected to a file (accents in the Windows console)."""
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass


def octets(n):
    return f'{n:,}'.replace(',', ' ')


# ============================================================================
# Project files
# ============================================================================
SCRIPT = 'script'


def chemin(projet, *parties):
    return os.path.join(projet, *parties)


# --------------------------------------------------------------------------- lecture JSON
_TRADUCTIONS = [
    (r"Expecting ',' delimiter", "missing comma between two items (often at the end of the previous line), "
                                "or missing quote in a text"),
    (r"Expecting ':' delimiter", "missing colon \":\" after a field name"),
    (r"Expecting property name enclosed in double quotes", "field name expected between quotes "
                                                          "(extra comma before \"}\" or \"]\"?)"),
    (r"Expecting value", "value expected (extra comma, or text without quotes?)"),
    (r"Unterminated string starting at", "unterminated text: closing quote missing"),
    (r"Invalid control character at", "forbidden character in a text (tab or line break typed directly: "
                                      "write \\n for a line break)"),
    (r"Invalid \\escape", "invalid backslash \"\\\" (write \\\\ to get one, "
                          "\\n for a line break, \\\" for a quote)"),
    (r"Invalid \\uXXXX escape", "invalid \\u sequence"),
    (r"Extra data", "extra content after the end of the data (extra closing brace?)"),
]


def _traduire(msg):
    for motif, fr in _TRADUCTIONS:
        if re.match(motif, msg):
            return fr
    return msg


def _extrait(texte, ligne, colonne, avant=1):
    lignes = texte.split('\n')
    out = []
    for n in range(max(1, ligne - avant), min(len(lignes), ligne) + 1):
        s = lignes[n - 1].rstrip('\r')
        col = colonne if n == ligne else None
        debut = 0
        if len(s) > 76:                              # long line: window around the column
            c = (col or len(s)) - 1
            debut = max(0, min(c - 38, len(s) - 76))
            s = ('…' if debut else '') + s[debut:debut + 76] + ('…' if debut + 76 < len(s) else '')
            if debut:
                debut -= 1
        out.append(f'{n:6d} | {s}')
        if col is not None:
            out.append(' ' * 9 + ' ' * max(0, col - 1 - debut) + '^')
    return '\n'.join(out)


def lire_json(path):
    """Reads a project JSON. Raises Erreur with file, line, column and excerpt on failure."""
    nom = os.path.basename(path)
    try:
        brut = open(path, 'rb').read()
    except OSError as ex:
        raise Erreur(f'{nom}: cannot read the file ({ex.strerror})')
    if brut.startswith(b'\xef\xbb\xbf'):
        raise Erreur(f'{nom}: the file starts with a "BOM" mark.\n'
                     f'Save it again as "UTF-8" (without BOM) in the text editor.')
    try:
        texte = brut.decode('utf-8')
    except UnicodeDecodeError as ex:
        ligne = brut[:ex.start].count(b'\n') + 1
        raise Erreur(f'{nom}, line {ligne}: the file is not UTF-8 (byte {brut[ex.start]:#04x}).\n'
                     f'Save it again as "UTF-8" in the text editor.')
    try:
        return json.loads(texte)
    except json.JSONDecodeError as ex:
        raise Erreur(f'{nom}, line {ex.lineno}, column {ex.colno}: {_traduire(ex.msg)}\n'
                     + _extrait(texte, ex.lineno, ex.colno))


def ecrire_json(path, data):
    """Same layout as previous versions (minimal diff for the user)."""
    json.dump(data, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


# --------------------------------------------------------------------------- structure
def entrees(data, cle, nom, champs=('id',)):
    """Checks {cle: [ {id, traduction...}, ... ]} and returns the list."""
    if not isinstance(data, dict) or not isinstance(data.get(cle), list):
        raise Erreur(f'{nom}: list "{cle}" not found (the file must contain "{cle}": [ ... ])')
    liste = data[cle]
    for k, e in enumerate(liste):
        if not isinstance(e, dict):
            raise Erreur(f'{nom}: item no. {k + 1} of "{cle}" is not an object {{...}}')
        for c in champs:
            if c not in e:
                raise Erreur(f'{nom}: field "{c}" missing in item no. {k + 1} '
                             f'(id {e.get("id", "?")})')
        t = e.get('traduction')
        if t and not isinstance(t, str):
            raise Erreur(f'{nom} #{e.get("id", k)}: "traduction" must be a text between quotes')
    return liste


def traduction(e):
    """Translated text of an entry, or None (empty / missing / null)."""
    t = e.get('traduction')
    return t if t else None


def anciennes(path, cle):
    """Existing entries of a project JSON, indexed by id (for an export that keeps the translations)."""
    if not os.path.exists(path):
        return {}
    return {e['id']: e for e in entrees(lire_json(path), cle, os.path.basename(path))}
