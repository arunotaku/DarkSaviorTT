"""Reference disc: the USA or Europe dump, optionally restored with the uncensored Japanese content.

The reference is rebuilt in memory from the dumps each time it is needed (EXTRACT, GENERATE, check);
nothing is written to a "reference" folder any more.

Base disc: USA (NTSC) or Europe (PAL), recognized by its header (Disque.famille); every position of the
tool is that of the US disc, memoire.ici() gives it on the European disc.
Two modes, depending on the dumps given (or present in the tool folder):
  - base + JP (tracks 1 and 2 of both versions): uncensored version. Base disc, with from the Japanese
    version: cigarette pack (icon + 3D model), music, scenery (posters, bottles, neon signs, J.City,
    Star of David), characters (Bunnies, wagon boss, female warrior, demon woman) and their palettes;
  - base only (original version, or track 1 alone from the GUI): no modification.
Any .cue files are ignored: only the .bin names matter.
"""
import os
import re

from . import memoire as M
from .projet import Erreur
from .socle import Disque

US1 = 'Dark Savior (USA) (Track 1).bin'
US2 = 'Dark Savior (USA) (Track 2).bin'
JP1 = 'Dark Savior (Japan) (Track 1).bin'
JP2 = 'Dark Savior (Japan) (Track 2).bin'
EU1 = 'Dark Savior (Europe) (Track 1).bin'
EU2 = 'Dark Savior (Europe) (Track 2).bin'
PROJ = 'ASSETS'
OUT_DIR = 'out'
OUT_NAME = 'Dark Savior Translated'
P004 = 'D_SAVIOR/PROGRAM.004'


def t1(d, name): return os.path.join(d, name + ' (Track 1).bin')
def t2(d, name): return os.path.join(d, name + ' (Track 2).bin')
def cue(d, name): return os.path.join(d, name + '.cue')


# --------------------------------------------------------------------------- cigarette pack
def _pat(hexstr):
    """'03 00 fe ?? 02' -> binary regex (?? = any byte, 04|05 = alternatives)."""
    out = b''
    for tok in hexstr.split():
        if tok == '??':
            out += b'.'
        elif '|' in tok:
            out += b'[' + b''.join(re.escape(bytes([int(t, 16)])) for t in tok.split('|')) + b']'
        else:
            out += re.escape(bytes([int(tok, 16)]))
    return re.compile(out, re.S)


TEX_US_HEAD = bytes.fromhex('997776666666554544433221212111e18988777756666655555443332222111178aa9a9766777644')
TEX_JP_HEAD = bytes.fromhex('2222222222222222222222222222222221111111111111111111111111111112211bbbbbbbbbbbbb')
TEX_LEN = 928

# (name, US pattern, JP pattern)
ELEMENTS = [
    ('palette',
     '25 29 2d 6b 35 ad 3d ef 46 31 4e 73 5a d6 63 18 67 39 6b 5a 19 2d 04 65 04 87 0c ea 7f ff',
     '7b de 6b 5a 4a 52 08 42 4e d9 25 f4 19 91 11 20 57 31 26 21 1d c0 0c 10 7f ff ?? ?? ?? ??'),
    ('geometrie',
     '00 08 00 00 00 00 00 00 00 0c 00 00 00 0c 00 0c 00 0c 00 0c 00 18 00 0c 00 0c 00 18 00 00 00 0c '
     '00 18 00 0c 00 18 00 18 00 00 00 18 00 0c 00 0c 00 18 00 01',
     '00 08 00 00 00 00 00 00 00 0c 00 00 00 0c 00 0c 00 0c 00 0c 00 18 00 0c 00 0c 00 18 00 00 00 0c '
     '00 0c 00 0c 00 18 00 0c 00 00 00 18 00 18 00 0c 00 18 00 01'),
    ('uv',
     '03 00 fe 02 02 00 01 03 00 03 fd 01 00 01 00 01 00',
     '03 00 02 fe 02 00 02 03 00 03 fd 01 00 01 00 01 00'),
    ('faces',
     '00 18 04|05 ?? 01 02 03 04 00 00 04|05 ?? 03 05 06 04 00 00 c4|c5 ?? 03 05 07 02 00 00 ff ff',
     '00 18 44|45 ?? 01 02 03 04 80 00 04|05 ?? 02 05 06 01 40 00 c4|c5 ?? 02 05 07 03 10 00 ff ff'),
]
SUBPAL = ('7f ff 19 2d 04 65 04 87 0c ea 7f ff', '7f ff 1d c0 0c 10 7f ff 7f ff 7f ff')


def patch_map(us, jp):
    """Returns (patched bytes, report) or (None, reason) if the map cannot be handled safely."""
    out = bytearray(us)
    tu = [m.start() for m in re.finditer(re.escape(TEX_US_HEAD), us)]
    tj = [m.start() for m in re.finditer(re.escape(TEX_JP_HEAD), jp)]
    if not tu:
        return None, 'no object'
    if len(tu) != 1 or len(tj) != 1:
        return None, f'ambiguous texture (US {len(tu)}, JP {len(tj)})'
    out[tu[0]:tu[0] + TEX_LEN] = jp[tj[0]:tj[0] + TEX_LEN]
    done = ['texture']
    for name, pu, pj in ELEMENTS:
        mu = list(_pat(pu).finditer(us)); mj = list(_pat(pj).finditer(jp))
        if len(mj) != 1 or not mu:
            return None, f'{name} not found or ambiguous (US {len(mu)}, JP {len(mj)})'
        b = mj[0].start()
        L = mu[0].end() - mu[0].start()
        if len(mu) > 1:
            # several objects of the same shape: keep the one whose surroundings (64 bytes before / after)
            # look most like those of the JP object
            def score(a):
                ctx_u = us[a - 64:a] + us[a + L:a + L + 64]
                ctx_j = jp[b - 64:b] + jp[b + L:b + L + 64]
                return sum(x == y for x, y in zip(ctx_u, ctx_j))
            sc = sorted(((score(m.start()), m.start()) for m in mu), reverse=True)
            if not (sc[0][0] == 128 and sc[1][0] < 128) and (sc[0][0] < 100 or sc[0][0] - sc[1][0] < 20):
                return None, f'{name} ambigu (US {len(mu)} candidats, scores {[x[0] for x in sc[:3]]})'
            a = sc[0][1]
        else:
            a = mu[0].start()
        wild = [i for i, t in enumerate(pj.split()) if t == '??' and i < len(pu.split()) and pu.split()[i] == '??']
        seg = bytearray(jp[b:b + L])
        for i in wild:                       # polygon numbers: those of the US map
            seg[i] = us[a + i]
        out[a:a + L] = seg
        done.append(name)
    mu = [m.start() for m in _pat(SUBPAL[0]).finditer(bytes(out))]
    mj = [m.start() for m in _pat(SUBPAL[1]).finditer(jp)]
    if len(mu) == len(mj):
        for a, b in zip(mu, mj):
            out[a:a + 12] = jp[b:b + 12]
        if mu:
            done.append(f'sous-palettes x{len(mu)}')
    else:
        return None, f'inconsistent sub-palettes (US {len(mu)}, JP {len(mj)})'
    return bytes(out), ', '.join(done)


ICON_US_OFF, ICON_JP_OFF, ICON_LEN = 0x18EDC, 0x1CA60, 0x120   # 3x3 tiles 8x8, 4 bpp


def patch_icon(p004_us, p004_us_orig, p004_jp):
    """Replaces the chocolate icon with the cigarettes one. Checks the surroundings before writing."""
    o = M.ici(M.P004, ICON_US_OFF)
    us_icon = p004_us_orig[o:o + ICON_LEN]
    jp_icon = p004_jp[ICON_JP_OFF:ICON_JP_OFF + ICON_LEN]
    ctx_ok = (p004_us_orig[o - 0x100:o] == p004_jp[ICON_JP_OFF - 0x100:ICON_JP_OFF] and
              p004_us_orig[o + ICON_LEN:o + ICON_LEN + 0x100] ==
              p004_jp[ICON_JP_OFF + ICON_LEN:ICON_JP_OFF + ICON_LEN + 0x100])
    if not ctx_ok or p004_us[o:o + ICON_LEN] != us_icon:
        return False
    p004_us[o:o + ICON_LEN] = jp_icon
    return True


def restaurer_cartes(disc, jp, j):
    ok, skipped = 0, []
    for name in sorted(disc.files):
        if not name.startswith('D_SAVIOR/PROGRAM.') or name not in jp.files:
            continue
        us_data = disc.read_file(name)
        if TEX_US_HEAD not in us_data:
            continue
        new, msg = patch_map(us_data, jp.read_file(name))
        if new is None:
            skipped.append(f'{name} ({msg})'); continue
        disc.write_file(name, new); ok += 1
    j.ok(f"Cigarette pack restored in {ok} map(s)")
    for s_ in skipped:
        j.info('skipped: ' + s_)


# --------------------------------------------------------------------------- music
def cdda_entries(disc):
    return sorted((n, v) for n, v in disc.files.items() if n.startswith('DS_CDDA/'))


def msf(sectors):
    return '%02d:%02d:%02d' % (sectors // 4500, (sectors // 75) % 60, sectors % 75)


def pointer_musiques(disc, jp):
    """The 13 music tracks point to the JP audio track (placed after track 1). Returns the cue lines."""
    us_t1, jp_t1 = disc.sector_count(), jp.sector_count()
    entries = cdda_entries(jp)
    for name, (lba, size) in entries:
        disc.set_record(name, lba - jp_t1 + us_t1, size)
    return [f'    INDEX {k:02d} {msf(lba - jp_t1)}' for k, (name, (lba, size)) in enumerate(entries, 1)]


def ecrire_cue(path, bin1, bin2, index):
    """bin2 = None: one-track cue (US version only, no audio track)."""
    lines = [f'FILE "{bin1}" BINARY', '  TRACK 01 MODE1/2352', '    INDEX 01 00:00:00']
    if bin2:
        lines += [f'FILE "{bin2}" BINARY', '  TRACK 02 AUDIO', '    INDEX 00 00:00:00'] + index
    open(path, 'w', newline='\r\n').write('\n'.join(lines) + '\n')


# --------------------------------------------------------------------------- other censorship
# Scenery: complete Japanese maps. In the US version, walls, posters and neon signs were reworked with
# their geometry, so the textures alone cannot be taken over (checked in game).
CARTES_JP = {
    9: 'bar (bottles, graffiti)',
    11: 'town (bar, posters)',
    30: 'town, other time (bar, posters)',
    56: 'town, other time (bar, posters)',
    78: 'town, other time (bar, posters)',
    27: 'J.City (neon signs)',
    50: 'J.City (neon signs, posters)',
    67: 'J.City (wall reliefs)',
    69: 'J.City, other time (neon signs)',
    107: 'J.City, variant (neon signs)',
    46: 'Star of David',
    48: 'Star of David',
    51: 'Star of David',
    71: 'Star of David',
}

# Characters: Japanese sprite banks (same space reserved on the disc)
SPRITES_JP = {
    210: 'Bunny', 211: 'Bunny', 240: 'Bunny on the ground', 241: 'Bunny on the ground',
    165: 'wagon boss (skull)', 175: 'wagon boss (skull)',
    125: 'female warrior', 307: 'female warrior on the ground',
    174: 'demon woman', 279: 'demon woman', 281: 'demon woman',
    164: 'schoolgirl (fight, big portrait)',
}

# The same banks are copied in the scene files (concatenated sprite banks, read one after the
# other according to the size of each bank). Each US bank is replaced there by its JP version;
# the header and the order of the US scene are kept.
SCENES = [172, 340, 345, 352, 356, 361, 381, 391, 398, 400, 412, 423, 428, 437]

# Character palettes (PROGRAM.002 table, 16 colors): (JP no., US no.)
P002 = 'D_SAVIOR/PROGRAM.002'
PAL_US, PAL_JP = 0x13348, 0x132C0
PALETTES = [(81, 80, 'red / purple Bunny'), (82, 81, 'black Bunny'), (15, 15, 'female warrior / Bunny'),
            (37, 36, 'schoolgirl')]


def _p(n):
    return 'D_SAVIOR/PROGRAM.%03d' % n


def _verifier_palettes(us, jp):
    """The tables are in place (palette 0, Garian's, must be identical)."""
    return us[PAL_US:PAL_US + 32] == jp[PAL_JP:PAL_JP + 32]


# Palette of the small portrait (health bar) of the fighters: byte +0xB (0-3) of the character table of
# PROGRAM.004 (16 bytes per k, RAM 0x2A7200; US 0x15200, JP 0x15380). The US version gives GALLON
# (k 68 = Parallel II, k 69 = Parallel IV) palette 2 instead of the Japanese palette 1.
PERSOS_US, PERSOS_JP = 0x15200, 0x15380
PALETTES_PORTRAITS = [(68, 'GALLON (Parallel II)'), (69, 'GALLON (Parallel IV)')]


PETIT_MOTIF = bytes.fromhex('1111111114444444')      # top of the frame of the 1st portrait of the table
PETIT_TAILLE = 0x120                                   # 9 tiles 8x8 in 4 bits
# (portrait no. in the PROGRAM.507 table, number of copies on the disc, who)
PETITS = [(19, 4, 'wagon boss'),           # 507, 508, 517 and the copy of 517 in 004
          (1, 8, 'schoolgirl')]            # no. 1 of the 4 banks, 508 no. 24, 517 no. 13, 2 in 004
PETIT_FICHIERS = ['D_SAVIOR/PROGRAM.507', 'D_SAVIOR/PROGRAM.508', 'D_SAVIOR/PROGRAM.509',
                  'D_SAVIOR/PROGRAM.517', 'D_SAVIOR/PROGRAM.004']


def restaurer_censure(disc, jp, j):
    # 1. scenery
    for n, quoi in CARTES_JP.items():
        a, b = disc.read_file(_p(n)), jp.read_file(_p(n))
        if len(a) != len(b):
            raise Erreur(f'PROGRAM.{n:03d}: unexpected size, is the JP dump different from the expected one?')
        disc.write_file(_p(n), b)
    j.ok('Japanese scenery: ' + ', '.join(sorted(set(CARTES_JP.values()))) +
         f' ({len(CARTES_JP)} maps)')
    # 2. characters (own files)
    paires = {}
    for n in SPRITES_JP:
        us, jj = disc.read_file(_p(n)), jp.read_file(_p(n))
        paires[n] = (us, jj)
        try:
            disc.remplacer_fichier(_p(n), jj)
        except ValueError as ex:
            raise Erreur(f'Sprites JP : {ex}')
    j.ok('Japanese characters: ' + ', '.join(sorted(set(SPRITES_JP.values()))))
    # 3. scenes that contain copies of these banks
    faits = []
    for s in SCENES:
        x = bytearray(disc.read_file(_p(s)))
        avant = bytes(x)
        for n, (us, jj) in paires.items():
            i = x.find(us)
            if i >= 0:
                x[i:i + len(us)] = jj
        if s == 400:
            # in the US version, the two Bunnies of this scene are replaced by a block of cheerleaders:
            # the Japanese scene (same header) is taken over as it is
            x = bytearray(jp.read_file(_p(s)))
        if bytes(x) != avant:
            try:
                disc.remplacer_fichier(_p(s), bytes(x))
            except ValueError as ex:
                raise Erreur(f'Scenes: {ex}')
            faits.append(s)
    j.ok(f'Scenes updated: {len(faits)} (' + ', '.join(f'PROGRAM.{s:03d}' for s in faits) + ')')
    # 4. palettes
    us2, jp2 = bytearray(disc.read_file(P002)), jp.read_file(P002)
    if not _verifier_palettes(us2, jp2):
        raise Erreur('PROGRAM.002: palette table not found')
    for pj, pu, quoi in PALETTES:
        us2[PAL_US + 32 * pu:PAL_US + 32 * pu + 32] = jp2[PAL_JP + 32 * pj:PAL_JP + 32 * pj + 32]
    disc.write_file(P002, bytes(us2))
    j.ok('Japanese palettes: ' + ', '.join(f'{q} (JP {a})' for a, b, q in PALETTES))
    # 5. small fight portraits (health bar): 3x3 uncompressed tiles, in the portrait tables
    #    of the dialogue banks (and the copy of PROGRAM.517 in PROGRAM.004).
    #    The big portraits are in the character files, already taken over entirely.
    def portrait(x, i):
        o = x.find(PETIT_MOTIF) + PETIT_TAILLE * i
        return x[o:o + PETIT_TAILLE]
    ref_us, ref_jp = disc.read_file(PETIT_FICHIERS[0]), jp.read_file(PETIT_FICHIERS[0])
    for i, attendu, qui in PETITS:
        us_img, jp_img = portrait(ref_us, i), portrait(ref_jp, i)
        if us_img == jp_img or len(us_img) != PETIT_TAILLE:
            raise Erreur(f'Small portrait ({qui}) not found (dumps different from the expected ones?)')
        n = 0
        for f in PETIT_FICHIERS:
            x = disc.read_file(f)
            c = x.count(us_img)
            if c:
                disc.write_file(f, x.replace(us_img, jp_img))
                n += c
        if n != attendu:
            raise Erreur(f'Small portrait ({qui}): {n} copy(ies) found, {attendu} expected')
    j.ok('Small fight portraits: ' + ', '.join(q for _, _, q in PETITS))
    # 6. palette of the small portraits (health bar)
    x = bytearray(disc.read_file(P004))
    for k, qui in PALETTES_PORTRAITS:
        u, p = M.ici(M.P004, PERSOS_US) + 16 * k, PERSOS_JP + 16 * k
        e_us, e_jp = x[u:u + 16], jp.read_file(P004)[p:p + 16]
        if e_us[:0xB] != e_jp[:0xB] or e_us[0xC:] != e_jp[0xC:]:
            raise Erreur(f'Small portrait palette ({qui}): character table not found')
        x[u + 0xB] = e_jp[0xB]
    disc.write_file(P004, bytes(x))
    j.ok('Small portrait palettes: ' + ', '.join(q for _, q in PALETTES_PORTRAITS))


# --------------------------------------------------------------------------- PAL countdown (European disc)
# The game logic runs once every 2 video frames: 30 times/s in NTSC, 25 times/s in PAL (to be measured in game);
# movements are the same per logic frame on both discs (PROGRAM.001/002/005/006 identical). The European
# countdown was converted to real time (one minute = 3000 units of 2 per frame instead of 3600), which leaves
# the PAL player 17 % fewer actions. It is given back the USA value: one minute = 1800 logic frames, as on the
# USA and Japanese discs (72 s of real time in PAL).
# PROGRAM.002 (RAM 0x0600C000, routine 0x0600D05C, counter 0x060FE14E): (offset, Europe, USA)
COMPTE_002 = [(0x11C0, 0x0BB6, 0x0E0E),     # reset after one minute
              (0x11C4, 0x0BB8, 0x0E10),     # units per minute
              (0x11C6, 0x05DC, 0x0708),     # half minute
              (0x107BE, 0x05DC, 0x0708)]    # half minute (literal used at 0x0601C61E)
# PROGRAM.004, display function 0x296140 (Europe): seconds = units / 50, hundredths = 2 * (units % 50).
# Rewritten as seconds = units / 60, hundredths = (units % 60) * 100 / 60, like the USA function 0x29614C.
AFFICHAGE_004 = [
    (0x4324, '51eb851f', '44444445'),       # literal of the only mov.l at 0x415E: 2^36 / 50 -> 2^36 / 60
    (0x41C8, '010a1f13e0001f0250f251f31f021f1351f3e2324109410901276b3d001a3708677d377c',
     # sts mach,r1 / shlr2 r1 x2 / mov #60,r2 / mul.l r2,r1 / extu.w r3,r11 / sts macl,r0 / sub r0,r7 /
     # extu.w r7,r7 / mov #100,r2 / mul.l r2,r7 / sts macl,r7 / dmulu.l r6,r7 / sts mach,r7 / shlr2 r7 x2 / nop x2
     '010a41094109e23c01276b3d001a3708677de264072707'
     '1a3765070a470947090009' '0009'),
]


def corriger_compte_pal(disc, j):
    """European disc: countdown at the speed of the USA one (in game frames). Checks the original bytes."""
    x = bytearray(disc.read_file(P002))
    for off, eu, us in COMPTE_002:
        if x[off:off + 2] != eu.to_bytes(2, 'big'):
            raise Erreur(f'PROGRAM.002: unexpected countdown value at {off:#x} (is the dump the original one?)')
        x[off:off + 2] = us.to_bytes(2, 'big')
    y = bytearray(disc.read_file(P004))
    for off, avant, apres in AFFICHAGE_004:
        a, b = bytes.fromhex(avant), bytes.fromhex(apres)
        if len(a) != len(b) or y[off:off + len(a)] != a:
            raise Erreur(f'PROGRAM.004: unexpected countdown display at {off:#x} (is the dump the original one?)')
        y[off:off + len(a)] = b
    disc.write_file(P002, bytes(x))
    disc.write_file(P004, bytes(y))
    j.ok('PAL countdown: same speed as the USA one (one minute = 1800 game frames)')


# --------------------------------------------------------------------------- reference disc (in memory)
AIDE_DUMPS = (
    "Put the BIN tracks in the tool folder (next to DS Trad.bat), with these exact names "
    "(.cue files are ignored; Europe instead of USA works the same way):\n"
    f"  Uncensored version (recommended):\n    {US1}\n    {JP1}\n    {JP2}\n"
    f"  Original version:\n    {US1}\n    {US2}")

# 'base' = the USA or Europe disc (libelle() puts its name)
MODE_JP, MODE_US = 'base + JP (uncensored)', 'Original base'
MODE_US_SEUL = 'base only (track 1)'      # GUI, no track 2 given: no audio track, one-track cue

# SHA-1 of the track 1 dumps this tool was developed with (checked when the reference is built;
# a different hash only produces a warning)
SHA1_CONNUS = {
    'us': (US1, 'd386d2a925c66111910c13cf3a06cde1274988d7'),
    'eu': (EU1, 'f620789ddec4023d24cf6f4f63072d847ab1e87b'),
    'jp': (JP1, '4e459190bc6e19691a38f5fa3708acae806b2aaa'),
}


def libelle(mode, famille):
    """Mode with the name of the base disc ('Europe + JP (uncensored)'...)."""
    nom = M.NOMS_FAMILLES.get(famille, 'USA')
    return mode.replace('Original base', f'Original {nom}').replace('base', nom)


def famille_fichier(path):
    """Family of a track 1 from its first sector only (quick, for the GUI); None if unreadable."""
    try:
        with open(path, 'rb') as f:
            zones = f.read(16 + 0x50)[16 + 0x40:16 + 0x50]
    except OSError:
        return None
    if b'U' in zones:
        return 'us'
    return 'eu' if b'E' in zones else ('jp' if b'J' in zones else None)


class Reference:
    """Reference disc, rebuilt in memory from the dumps each time it is needed (nothing is written to disk).
    disque : track 1 (patched), piste2 : path of the audio track to copy next to the output (or None),
    index : cue INDEX lines of track 2, us1 : path of the original base track 1 (base of the xdelta patch),
    famille : 'us' or 'eu' (base disc)."""

    def __init__(self, mode, disque, us1, piste2, index, famille='us'):
        self.mode, self.disque, self.us1, self.piste2, self.index = mode, disque, us1, piste2, index
        self.famille = famille


def chemins_par_defaut(root):
    """Dumps of the tool folder: the USA one, otherwise the European one, as the base."""
    us = os.path.exists(os.path.join(root, US1)) or not os.path.exists(os.path.join(root, EU1))
    b1, b2 = (US1, US2) if us else (EU1, EU2)
    return {'US1': os.path.join(root, b1), 'US2': os.path.join(root, b2),
            'JP1': os.path.join(root, JP1), 'JP2': os.path.join(root, JP2)}


def mode_disponible(root, j=None):
    """Reference mode possible with the dumps present. Raises Erreur if the base dump is missing."""
    ch = chemins_par_defaut(root)
    ok = {k: os.path.exists(p) for k, p in ch.items()}
    if not ok['US1']:
        raise Erreur(f'USA or Europe dump not found: {US1} (or {EU1}).\n' + AIDE_DUMPS)
    if ok['JP1'] and ok['JP2']:
        return MODE_JP          # the JP audio track replaces the base one: track 2 not needed
    if not ok['US2']:
        manque = [os.path.basename(ch[k]) for k in ('US2', 'JP1', 'JP2') if not ok[k]]
        raise Erreur('Incomplete dumps: ' + ', '.join(manque) + ' missing.\n' + AIDE_DUMPS)
    if j and (ok['JP1'] or ok['JP2']):
        manque = JP2 if ok['JP1'] else JP1
        j.attention(f'Incomplete Japanese dump ({manque} missing): original version, nothing restored. '
                    f'Both Japanese tracks are required.')
    return MODE_US


def mode_depuis_chemins(chemins):
    """Mode implied by the paths chosen in the GUI (base track 1 required, JP1 + JP2 or US2 optional)."""
    if chemins.get('JP1') and chemins.get('JP2'):
        return MODE_JP
    return MODE_US if chemins.get('US2') else MODE_US_SEUL


def _verifier_sha1(famille, disque, j):
    nom, attendu = SHA1_CONNUS[famille]
    if disque.sha1() != attendu:
        j.attention(f'{nom}: SHA-1 differs from the dump this tool was developed with. '
                    f'Patches may fail on a different dump.')


def construire(root, j, chemins=None):
    """Builds the reference disc in memory and returns a Reference.
    chemins (GUI): {'US1': ..., 'JP1': ..., 'JP2': ...} (full paths, JP optional); 'US1' / 'US2' are the
    tracks of the base disc, USA or Europe. Without chemins: dumps looked up in the tool folder under
    their usual names."""
    if chemins:
        if not os.path.exists(chemins.get('US1') or ''):
            raise Erreur('USA or Europe dump (track 1) not found.')
        jp = bool(chemins.get('JP1') and chemins.get('JP2'))
        if jp and not (os.path.exists(chemins['JP1']) and os.path.exists(chemins['JP2'])):
            raise Erreur('Japanese dump not found (both tracks are required).')
        if chemins.get('US2') and not jp and not os.path.exists(chemins['US2']):
            raise Erreur('USA or Europe dump (track 2) not found.')
        mode = mode_depuis_chemins(chemins)
        chemins = {'US1': chemins['US1'], 'US2': chemins.get('US2'),
                   'JP1': chemins.get('JP1'), 'JP2': chemins.get('JP2')}
    else:
        mode = mode_disponible(root, j)
        chemins = chemins_par_defaut(root)
    disc = Disque(chemins['US1'])
    famille = disc.famille()
    M.choisir_famille(famille)
    j.info(f'Building the reference disc in memory, mode {libelle(mode, famille)}...')
    _verifier_sha1(famille, disc, j)
    if famille == 'eu':
        corriger_compte_pal(disc, j)
    if mode == MODE_JP:
        jp = Disque(chemins['JP1'])
        if jp.famille() != 'jp':
            raise Erreur('The "JP" track 1 is not the Japanese disc.')
        _verifier_sha1('jp', jp, j)
        p004 = bytearray(disc.read_file(P004))
        if not patch_icon(p004, disc.read_file(P004), jp.read_file(P004)):
            raise Erreur('Cigarette pack icon not found (is the base dump the original one?)')
        disc.write_file(P004, bytes(p004))
        j.ok('Cigarette pack inventory icon restored')
        restaurer_cartes(disc, jp, j)
        restaurer_censure(disc, jp, j)
        index = pointer_musiques(disc, jp)
        piste2 = chemins['JP2']
        j.ok(f'Music: {len(index)} tracks pointed to the Japanese audio')
    elif mode == MODE_US_SEUL:
        piste2, index = None, []
        j.ok(f'{M.NOMS_FAMILLES[famille]} version only (track 1): no audio track in the result')
    else:
        t1n = disc.sector_count()
        index = [f'    INDEX {k:02d} {msf(lba - t1n)}'
                 for k, (name, (lba, size)) in enumerate(cdda_entries(disc), 1)]
        piste2 = chemins['US2']
        j.ok(f'Original {M.NOMS_FAMILLES[famille]} version' + (', unmodified' if famille == 'us' else ''))
    return Reference(libelle(mode, famille), disc, chemins['US1'], piste2, index, famille)
