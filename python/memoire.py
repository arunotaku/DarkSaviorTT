"""Memory layout: the only place that knows where each block of data goes.

Map of the zones used by the translation (file addresses, and RAM load address):

  PROGRAM.004 (RAM 0x292000)
    0x24704-0x25619  names and menus table (10-bit texts) ............ "P004 names table"
    0x25618-0x2562C  "Yes", "No", ":" of the dialogues (16 bits) ..... "P004 yes/no"
                     (byte 0x25618 is shared by the two zones: always zero)
    0x2562C-0x26024  Huffman trees of the dialogues .................... "P004 trees"
    0x27000-0x3E000  copy of PROGRAM.517 (mirror, updated at the end)
  PROGRAM.507/508/509/517 (RAM 0x2B9000, same addresses for the 4 banks)
    end of file      common block for whatever no longer fits in place .. "end of banks"
  PROGRAM.506 (RAM 0x06030000)
    0x24CD4-0x25410  main menu texts ................................... "506 main menu"
  PROGRAM.439 (RAM 0x060A0000)
    0x0C354-0x0D6D8  compressed Sound Test font (LZSS) .................. "439 font"
    0x28E44-0x29310  Sound Test texts ................................... "439 texts"
  PROGRAM.495 (RAM 0x060A0000, hidden mini-game)
    0x24110-0x24444  mini-game texts .................................... "495 texts"
  0BOOT.BIN (RAM 0x06010000): zones of the title screen images, declared by the image engine.

Each data source asks for a Bloc to be placed, giving its candidate zones in order of preference
(the first one is the original location). Blocks are placed in order of priority (Bloc.ordre):
the first to arrive takes an exclusive zone. Only then are the data written, the zones padded
with zeros and the pointers fixed.

The Rom class holds the content of track 1 being prepared: the reference is read once, modified
files are working copies in memory, written all at once at the end.
Each write declares its author: two authors writing at the same place in a file raise an
internal error (safeguard against overlaps).
"""
import re
import struct

from .projet import Erreur, octets


# ============================================================================
# ROM in memory
# ============================================================================
class Rom:
    def __init__(self, disque):
        self.disque = disque
        choisir_famille(disque.famille())
        self._orig = {}
        self._trav = {}
        self._ecrits = {}          # file -> [(start, end, author)]

    # ---- lecture -----------------------------------------------------------
    def original(self, nom):
        if nom not in self._orig:
            self._orig[nom] = self.disque.read_file(nom)
        return self._orig[nom]

    def lire(self, nom):
        """Current content (working copy if the file has already been modified)."""
        return self._trav[nom] if nom in self._trav else self.original(nom)

    def travail(self, nom):
        if nom not in self._trav:
            self._trav[nom] = bytearray(self.original(nom))
        return self._trav[nom]

    def taille(self, nom):
        return self.disque.files[nom][1]

    # ---- writing -----------------------------------------------------------
    def ecrire(self, nom, debut, donnees, auteur):
        fin = debut + len(donnees)
        buf = self.travail(nom)
        if fin > len(buf):
            raise ValueError(f'{nom}: write outside the file ({debut:#x}-{fin:#x})')
        for a, b, qui in self._ecrits.get(nom, ()):
            if qui != auteur and a < fin and debut < b:
                raise AssertionError(f'{nom}: {auteur} writes in {a:#x}-{b:#x} already written by {qui}')
        self._ecrits.setdefault(nom, []).append((debut, fin, auteur))
        buf[debut:fin] = donnees

    def agrandir(self, nom, taille):
        """Makes the working copy of a file longer (zeros), up to taille bytes. The disc file is
        then rewritten with its new size if it fits in its reserved sectors (Disque.remplacer_fichier)."""
        buf = self.travail(nom)
        if taille > len(buf):
            buf.extend(bytes(taille - len(buf)))

    def remplacer(self, nom, donnees, auteur):
        """Replaces the whole file (same size): its written zones start again from zero."""
        if len(donnees) != len(self.original(nom)):
            raise ValueError(f'{nom}: size changed')
        self._trav[nom] = bytearray(donnees)
        self._ecrits[nom] = []

    def modifies(self):
        return {n: bytes(b) for n, b in self._trav.items() if bytes(b) != self.original(n)}

    def appliquer(self):
        """Writes the modified files into the disc image (in memory). Returns their list."""
        mods = self.modifies()
        for nom in sorted(mods):
            if len(mods[nom]) != self.disque.files[nom][1]:
                self.disque.remplacer_fichier(nom, mods[nom])      # size changed (legend images)
            else:
                self.disque.write_file(nom, mods[nom])
        return sorted(mods)


# ============================================================================
# Disc of the reference: USA or Europe
# ============================================================================
# Every position written in the code of the tool (offsets, RAM addresses, zones) is that of the US disc.
# The European disc (PAL) has the same data, but three files are laid out differently: ici() gives
# the position on the disc being processed. Segments (start in the US file, shift; None = code
# rewritten for 50 Hz, nothing of the tool there) measured by aligning the US and European files:
#   PROGRAM.004: 0x0FDA-0x1008 and 0x413E-0x4600 rewritten (durations and countdown display in
#                50 Hz), data -80 bytes up to the copy of PROGRAM.517 (0x27000, same place);
#   PROGRAM.506: start of the code rewritten, then +48 bytes (main menu, fonts);
#   0BOOT.BIN:   start of the code rewritten, then +92 bytes (title screen).
FAMILLE = 'us'
FICHIER_506, FICHIER_TITRE = 'D_SAVIOR/PROGRAM.506', '0BOOT.BIN'
DECALAGES = {
    'eu': {
        'D_SAVIOR/PROGRAM.004': ((0, 0), (0x0FDA, None), (0x1008, -4), (0x413E, None), (0x4600, -80),
                                 (0x27000, 0)),
        FICHIER_506: ((0, 0), (0x00D2, None), (0x0A08, 48)),
        FICHIER_TITRE: ((0, 0), (0x0056, None), (0x0F00, 92)),
    },
}
NOMS_FAMILLES = {'us': 'USA', 'eu': 'Europe', 'jp': 'Japan'}


def choisir_famille(famille):
    global FAMILLE
    if famille not in ('us', 'eu'):
        raise Erreur(f'{NOMS_FAMILLES.get(famille, famille)} disc: only the USA and Europe discs can be '
                         f'translated (the Japanese one only completes them)')
    FAMILLE = famille


def ici(fichier, off):
    """Position on the disc being processed of the US position off of a file."""
    decalage = None
    for debut, d in DECALAGES.get(FAMILLE, {}).get(fichier, ((0, 0),)):
        if off >= debut:
            decalage = d
    if decalage is None:
        raise ValueError(f'{fichier} {off:#x}: no equivalent on the {NOMS_FAMILLES[FAMILLE]} disc')
    return off + decalage


def ram_ici(fichier, ram, base):
    """Same as ici() for a RAM address of a file loaded at base."""
    return base + ici(fichier, ram - base)


# ============================================================================
# Zones and placement
# ============================================================================
P004 = 'D_SAVIOR/PROGRAM.004'
BANQUES = ['D_SAVIOR/PROGRAM.507', 'D_SAVIOR/PROGRAM.508', 'D_SAVIOR/PROGRAM.509', 'D_SAVIOR/PROGRAM.517']
RAM_P004 = 0x292000
RAM_BANQUE = 0x2B9000
TAILLE_BANQUE = 0x17000

# placement priorities (smaller = placed first)
ORDRE_MENU_PRINCIPAL, ORDRE_NOMS, ORDRE_ARBRES, ORDRE_FIXE = 10, 20, 30, 50


class ZoneFixe:
    """Range of a file, occupied by a single block; the rest is filled with zeros."""

    def __init__(self, nom, fichier, debut, fin, ram_fichier, premier_octet_partage=False):
        self.nom, self.fichier, self.debut, self.fin = nom, fichier, debut, fin
        self.ram = ram_fichier + debut
        self.blocs = []
        self.premier_octet_partage = premier_octet_partage   # 1st byte shared with the previous zone (zero)

    @property
    def capacite(self):
        return self.fin - self.debut

    def accepte(self, bloc):
        return not self.blocs and len(bloc.donnees) <= self.capacite

    def ajouter(self, bloc):
        self.blocs.append(bloc)

    def ecrire(self, rom, journal):
        if not self.blocs:
            return True
        b = self.blocs[0]
        donnees, debut = b.donnees + bytes(self.capacite - len(b.donnees)), self.debut
        if self.premier_octet_partage:
            if donnees[0]:
                raise AssertionError(f'{self.nom}: the first byte must stay zero')
            donnees, debut = donnees[1:], debut + 1
        rom.ecrire(self.fichier, debut, donnees, self.nom)
        b.place(self, self.ram, rom)
        return True

    def utilise(self):
        return sum(len(b.donnees) for b in self.blocs)


class ZoneFinDeFichiers:
    """Same range at the end of several files (the 4 banks, loaded at the same address).

    Blocks are stored one after another (each aligned on 4 bytes); the whole is set at the end of
    the files, its start rounded down to a multiple of "granularite". The "plancher" (floor) is the
    end of the data specific to the files (text of the banks): the common block must not go past it.
    """

    def __init__(self, nom, fichiers, fin, ram_fichier, granularite=0x100):
        self.nom, self.fichiers, self.fin = nom, fichiers, fin
        self.ram_fichier, self.granularite = ram_fichier, granularite
        self.blocs = []
        self.plancher = 0
        self.debut = fin

    @property
    def capacite(self):
        return self.fin - self.plancher

    def accepte(self, bloc):
        return True                     # space is checked once all the blocks are known

    def ajouter(self, bloc):
        self.blocs.append(bloc)

    def _disposition(self):
        pos, out = 0, []
        for b in self.blocs:
            pos += -pos % 4
            out.append(pos)
            pos += len(b.donnees)
        return out, pos

    def utilise(self):
        return self._disposition()[1] if self.blocs else 0

    def ecrire(self, rom, journal):
        if not self.blocs:
            return True
        positions, total = self._disposition()
        self.debut = (self.fin - total) & ~(self.granularite - 1)
        if self.plancher > self.debut:
            noms = ', '.join(f'{b.nom} ({octets(len(b.donnees))} bytes)' for b in self.blocs)
            journal.erreur(f'Not enough room at the end of the banks: {octets(self.plancher - self.debut)} '
                           f'bytes missing.\nTo place there: {noms}.\nThe fullest bank (text) goes up to '
                           f'{octets(self.plancher)} bytes out of {octets(self.fin)}: shorten the texts.')
            return False
        for b, pos in zip(self.blocs, positions):
            for f in self.fichiers:
                rom.ecrire(f, self.debut + pos, b.donnees, self.nom)
            b.place(self, self.ram_fichier + self.debut + pos, rom)
        return True


class Bloc:
    """Data to place. pointeurs: [(file, position)] of the 32-bit words that designate the block;
    they must equal, in the reference, the RAM address of the first candidate zone."""

    def __init__(self, nom, donnees, candidats, ordre=ORDRE_FIXE, pointeurs=(), apres=None, conseil=''):
        self.nom, self.donnees, self.candidats = nom, bytes(donnees), list(candidats)
        self.ordre, self.pointeurs, self.apres, self.conseil = ordre, list(pointeurs), apres, conseil
        self.zone = self.ram = None

    def place(self, zone, ram, rom):
        self.zone, self.ram = zone, ram
        for f, pos in self.pointeurs:
            rom.ecrire(f, pos, struct.pack('>I', ram), 'pointeurs')
        if self.apres:
            self.apres(ram, rom)

    @property
    def deplace(self):
        return self.zone is not None and self.zone.nom != self.candidats[0]


class Memoire:
    def __init__(self, rom, journal):
        self.rom, self.journal = rom, journal
        self.zones = {}
        self.blocs = []
        self.miroirs = []
        self.occupations = []          # information lines for the table (non-relocatable files)
        for z in zones_du_jeu():
            self.declarer(z)

    def declarer(self, zone):
        self.zones[zone.nom] = zone
        return zone

    def zone(self, nom):
        return self.zones[nom]

    def demander(self, bloc):
        for f, pos in bloc.pointeurs:            # the pointer must designate the original location
            attendu = self.zones[bloc.candidats[0]].ram
            v = struct.unpack('>I', self.rom.original(f)[pos:pos + 4])[0]
            if v != attendu:
                raise ValueError(f'{bloc.nom}: unexpected pointer in {f} at {pos:#x} '
                                 f'({v:#x} instead of {attendu:#x}): is the reference the right one?')
        self.blocs.append(bloc)
        return bloc

    def miroir(self, source, dest, debut_dest):
        """After placement, copies the whole file "source" into "dest" from debut_dest."""
        self.miroirs.append((source, dest, debut_dest))

    def noter(self, libelle, utilise, capacite, unite='bytes'):
        self.occupations.append((libelle, utilise, capacite, unite))

    def placer(self):
        """Chooses a zone for each block then writes everything. Returns False on error."""
        ok = True
        for b in sorted(self.blocs, key=lambda b: b.ordre):
            for zn in b.candidats:
                z = self.zones[zn]
                if z.accepte(b):
                    z.ajouter(b)
                    break
            else:
                places = ' ; '.join(f'{zn}: {octets(self.zones[zn].capacite)}' for zn in b.candidats)
                self.journal.erreur(f'{b.nom}: {octets(len(b.donnees))} bytes, does not fit in any zone '
                                    f'(room: {places}).' + (f'\n{b.conseil}' if b.conseil else ''))
                ok = False
        if not ok:
            return False
        for z in self.zones.values():
            ok = z.ecrire(self.rom, self.journal) and ok
        if not ok:
            return False
        for src, dst, pos in self.miroirs:
            self.rom.ecrire(dst, pos, self.rom.lire(src), 'miroir ' + src)
        return True

    def tableau(self):
        lignes = []
        for libelle, u, c, unite in self.occupations:
            lignes.append((libelle, octets(u), octets(c), octets(c - u), f'{100 * u // c if c else 0} %', unite))
        for z in self.zones.values():
            if not z.blocs:
                continue
            u = z.utilise()
            c = z.capacite if not isinstance(z, ZoneFinDeFichiers) else z.fin - z.plancher
            contenu = ', '.join(b.nom for b in z.blocs if b.nom not in z.nom)
            lignes.append((z.nom + (f': {contenu}' if contenu else ''), octets(u), octets(c), octets(c - u),
                           f'{100 * u // c if c else 0} %', 'bytes'))
        lignes = _fusionner_banques(lignes)
        self.journal.tableau(('Zone', 'Used', 'Available', 'Free', 'Rate', 'Unit'), lignes,
                             ['<', '>', '>', '>', '>', '<'])


def _fusionner_banques(lignes):
    """Rows 'PROGRAM.507 intro_02', 'PROGRAM.508 intro_02'... with identical figures become one row
    'PROGRAM.507 / 508 intro_02'."""
    res, cles = [], {}
    for l in lignes:
        m = re.match(r'PROGRAM\.(\d+) (.+)$', l[0])
        if not m:
            res.append((l[0], l[1:], None)); continue
        cle = (m.group(2),) + tuple(l[1:])
        if cle in cles:
            cles[cle].append(m.group(1))
        else:
            cles[cle] = [m.group(1)]
            res.append((m.group(2), l[1:], cles[cle]))
    return [((f'PROGRAM.{" / ".join(ids)} {nom}' if ids else nom),) + tuple(vals) for nom, vals, ids in res]


def zones_du_jeu():
    def p004(debut, fin):
        return ici(P004, debut), ici(P004, fin)
    return [
        ZoneFixe('P004 names table', P004, *p004(0x24704, 0x25619), RAM_P004),
        ZoneFixe('P004 yes/no', P004, *p004(0x25618, 0x2562C), RAM_P004, premier_octet_partage=True),
        ZoneFixe('P004 trees', P004, *p004(0x2562C, 0x26024), RAM_P004),
        ZoneFixe('506 main menu', FICHIER_506, ici(FICHIER_506, 0x24CD4), ici(FICHIER_506, 0x25410), 0x06030000),
        ZoneFixe('439 texts', 'D_SAVIOR/PROGRAM.439', 0x28E44, 0x29310, 0x060A0000),
        ZoneFixe('439 font', 'D_SAVIOR/PROGRAM.439', 0xC354, 0xD6D8, 0x060A0000),
        ZoneFixe('495 texts', 'D_SAVIOR/PROGRAM.495', 0x24110, 0x24444, 0x060A0000),
        ZoneFinDeFichiers('end of banks', BANQUES, TAILLE_BANQUE, RAM_BANQUE),
    ]


def zone_du_jeu(nom):
    return next(z for z in zones_du_jeu() if z.nom == nom)
