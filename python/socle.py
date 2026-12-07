"""Base: disc image, LZSS compression, contextual Huffman and the text character set."""
import hashlib
import heapq
import itertools
import re
import struct


# ============================================================================
# Disc (BIN image MODE1/2352 + ISO9660)
# Saturn BIN image (MODE1/2352) and its ISO9660 file system.
#
# The whole image is loaded once in memory. Reading a file assembles the sectors in slices
# (memoryview) without intermediate copies; writing rebuilds (EDC/ECC) only the sectors whose
# content changes, and the image is written to disk only once (save).
# ============================================================================
SECTOR = 2352
USER = 2048
_HEAD = 16                      # sync (12) + header (4) before the user data

# ---- EDC / ECC (Mode 1) -------------------------------------------------
_EDC = []
for _i in range(256):
    _e = _i
    for _ in range(8):
        _e = (_e >> 1) ^ (0xD8018001 if _e & 1 else 0)
    _EDC.append(_e)
_ECC_F = [0] * 256
_ECC_B = [0] * 256
for _i in range(256):
    _j = (_i << 1) ^ (0x11D if _i & 0x80 else 0)
    _ECC_F[_i] = _j
    _ECC_B[_i ^ _j] = _i


def _edc(data):
    e, t = 0, _EDC
    for b in data:
        e = (e >> 8) ^ t[(e ^ b) & 0xFF]
    return e


def _ecc_block(sec, major, minor, mmult, minc, dst):
    size = major * minor
    f, bk = _ECC_F, _ECC_B
    for ma in range(major):
        idx = (ma >> 1) * mmult + (ma & 1)
        a = b = 0
        for _ in range(minor):
            t = sec[0x0C + idx]
            idx += minc
            if idx >= size:
                idx -= size
            a ^= t
            b ^= t
            a = f[a]
        a = bk[f[a] ^ b]
        sec[dst + ma] = a
        sec[dst + ma + major] = a ^ b


def build_mode1_sector(lba, user_data):
    """Builds a complete MODE1 sector (sync, header, EDC, ECC)."""
    assert len(user_data) == USER
    sec = bytearray(SECTOR)
    sec[0:12] = b'\x00' + b'\xff' * 10 + b'\x00'
    m = lba + 150

    def bcd(v):
        return ((v // 10) << 4) | (v % 10)
    sec[12] = bcd(m // (60 * 75)); sec[13] = bcd((m // 75) % 60); sec[14] = bcd(m % 75); sec[15] = 1
    sec[16:16 + USER] = user_data
    struct.pack_into('<I', sec, 0x810, _edc(sec[0:0x810]))
    _ecc_block(sec, 86, 24, 2, 86, 0x81C)
    _ecc_block(sec, 52, 43, 86, 88, 0x8C8)
    return bytes(sec)


class Disque:
    """Data track (MODE1/2352) in memory: ISO9660 files read and rewritten in place."""

    def __init__(self, path=None, data=None):
        self.path = path
        self.data = bytearray(data if data is not None else open(path, 'rb').read())
        self._mv = memoryview(self.data)
        self.files = {}           # name -> (lba, size)
        self.records = {}         # name -> (lba of the directory sector, position in the sector)
        self.secteurs_ecrits = 0
        self._read_fs()

    # ---- lecture -----------------------------------------------------------
    def read_sectors(self, lba, count):
        mv = self._mv
        return b''.join([mv[(lba + i) * SECTOR + _HEAD:(lba + i) * SECTOR + _HEAD + USER] for i in range(count)])

    def _read_fs(self):
        pvd = self.read_sectors(16, 1)
        if pvd[1:6] != b'CD001':
            raise ValueError("No ISO9660 file system in this track")
        root = pvd[156:156 + 34]
        self._walk(struct.unpack('<I', root[2:6])[0], struct.unpack('<I', root[10:14])[0], '')

    def _walk(self, lba, size, path):
        data = self.read_sectors(lba, (size + USER - 1) // USER)
        i = 0
        while i < len(data):
            ln = data[i]
            if ln == 0:
                i = (i // USER + 1) * USER
                continue
            r = data[i:i + ln]
            elba = struct.unpack('<I', r[2:6])[0]
            esz = struct.unpack('<I', r[10:14])[0]
            flags, nl = r[25], r[32]
            name = r[33:33 + nl]
            if name not in (b'\x00', b'\x01'):
                n = name.decode('ascii').split(';')[0]
                if flags & 2:
                    self._walk(elba, esz, path + n + '/')
                else:
                    self.files[path + n] = (elba, esz)
                    self.records[path + n] = (lba + i // USER, i % USER)
            i += ln

    def read_file(self, name):
        lba, size = self.files[name]
        return self.read_sectors(lba, (size + USER - 1) // USER)[:size]

    # ---- writing -----------------------------------------------------------
    def write_file(self, name, content):
        """Rewrites a file in place (same size). Only the modified sectors are rebuilt."""
        lba, size = self.files[name]
        if len(content) != size:
            raise ValueError(f"{name}: size {len(content)} != {size} (size changes not handled)")
        n = (size + USER - 1) // USER
        mv = self._mv
        for i in range(n):
            o = (lba + i) * SECTOR
            cur = mv[o + _HEAD:o + _HEAD + USER]
            chunk = content[i * USER:(i + 1) * USER]
            if len(chunk) < USER:                       # end of the last sector: existing content kept
                chunk = bytes(chunk) + bytes(cur[len(chunk):])
            if chunk == cur:
                continue
            self.data[o:o + SECTOR] = build_mode1_sector(lba + i, bytes(chunk))
            self.secteurs_ecrits += 1

    def place_reservee(self, name):
        """Number of sectors between the start of the file and the next file on the disc."""
        lba = self.files[name][0]
        suivants = [l for l, _ in self.files.values() if l > lba and l < self.sector_count()]
        return (min(suivants) if suivants else self.sector_count()) - lba

    def fin_donnees(self):
        """First sector after the last file of the data track (the sectors up to the end of the track are
        zeros and belong to no file); moves forward each time a file is relocated there."""
        if getattr(self, '_libre', None) is None:
            fin = max((l + (s + USER - 1) // USER for l, s in self.files.values() if l < self.sector_count()), default=0)
            self._libre = fin
        return self._libre

    def place_possible(self, name):
        """Sectors a file can take: its reserved room, or the free end of the track if that is larger."""
        return max(self.place_reservee(name), self.sector_count() - self.fin_donnees())

    def remplacer_fichier(self, name, content):
        """Replaces a file, even with a different size, if it fits in the reserved space
        (sectors up to the next file); otherwise it is moved to the free end of the data track (the
        old sectors stay as they were). The directory entry is updated."""
        lba, size = self.files[name]
        n = (len(content) + USER - 1) // USER
        place = self.place_reservee(name)
        if n > place:
            libre = self.fin_donnees()
            if libre + n > self.sector_count():
                raise ValueError(f'{name}: {n} sectors for {place} available')
            lba, self._libre = libre, libre + n
            self.deplace = getattr(self, 'deplace', []) + [(name, lba, n)]
            self.set_record(name, lba, size)
        mv = self._mv
        for i in range(n):
            chunk = bytes(content[i * USER:(i + 1) * USER]).ljust(USER, b'\x00')
            o = (lba + i) * SECTOR
            if chunk == mv[o + _HEAD:o + _HEAD + USER]:
                continue
            self.data[o:o + SECTOR] = build_mode1_sector(lba + i, chunk)
            self.secteurs_ecrits += 1
        if len(content) != size:
            self.set_record(name, lba, len(content))

    def set_record(self, name, lba, size):
        """Changes the position / size of a file in its ISO9660 directory entry."""
        slba, off = self.records[name]
        sec = bytearray(self.read_sectors(slba, 1))
        struct.pack_into('<I', sec, off + 2, lba); struct.pack_into('>I', sec, off + 6, lba)
        struct.pack_into('<I', sec, off + 10, size); struct.pack_into('>I', sec, off + 14, size)
        o = slba * SECTOR
        self.data[o:o + SECTOR] = build_mode1_sector(slba, bytes(sec))
        self.files[name] = (lba, size)

    def sector_count(self):
        return len(self.data) // SECTOR

    def famille(self):
        """'us', 'eu' or 'jp', from the area symbols of the disc header (sector 0, 0x40: "JTU" in the
        USA, "E" in Europe, "J" in Japan)."""
        zones = bytes(self.read_sectors(0, 1)[0x40:0x50])
        if b'U' in zones:
            return 'us'
        return 'eu' if b'E' in zones else 'jp'

    def sha1(self):
        return hashlib.sha1(self._mv).hexdigest()

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self._mv)



# ============================================================================
# LZSS
# LZSS (Okumura) as used by the game (0BOOT, PROGRAM.439...).
#
# Ring of 4096 zero bytes, initial position 0xFEE, flags LSB first (1 = literal),
# reference = 2 bytes: pos = b0 | (b1 & 0xF0) << 4, length = (b1 & 0x0F) + 3.
# ============================================================================
def lzss_decompress(src, out_size=None):
    ring = bytearray(4096); r = 0xFEE
    out = bytearray(); i = 0; flags = 0
    n = len(src)
    while i < n:
        flags >>= 1
        if not (flags & 0x100):
            flags = src[i] | 0xFF00; i += 1
        if i >= n:
            break
        if flags & 1:
            c = src[i]; i += 1
            out.append(c); ring[r] = c; r = (r + 1) & 0xFFF
        else:
            if i + 1 >= n:
                break
            b0, b1 = src[i], src[i + 1]; i += 2
            pos = b0 | ((b1 & 0xF0) << 4); ln = (b1 & 0x0F) + 3
            for k in range(ln):
                c = ring[(pos + k) & 0xFFF]
                out.append(c); ring[r] = c; r = (r + 1) & 0xFFF
        if out_size and len(out) >= out_size:
            break
    return bytes(out)


def lzss_compress(data):
    """Compatible compression, with optimal parsing (dynamic programming).

    References may point into the initial zeros of the ring and overlap, as in the game's
    decompressor. The result is strictly that of v0.16 (same candidates, same tie-breaks):
    only useless checks were removed.
    """
    n = len(data)
    START = 0xFEE
    pre = 4096 - 18                      # 4078 zeros (ring before 0xFEE) then the data
    buf = bytes(pre) + data
    nb = len(buf)
    # hash chains on 3 bytes
    head = {}
    prev = [-1] * nb
    for p in range(nb - 2):
        k = buf[p:p + 3]
        prev[p] = head.get(k, -1)
        head[k] = p
    WIN = 4096 - 18

    def matches(i):
        """Sequence of (length, source) strictly increasing in length, as in v0.16."""
        res = []
        if i + 3 > nb:
            return res
        lim = min(18, nb - i)
        p = prev[i]; tries = 0
        best = 2
        while p >= 0 and i - p < WIN and tries < 256:
            # a candidate can only beat "best" if byte no. best matches
            if best < lim and buf[p + best] == buf[i + best]:
                L = 0
                while L < lim and buf[p + L] == buf[i + L]:
                    L += 1
                if L > best:
                    best = L; res.append((L, p))
                    if L == 18:
                        break
            p = prev[p]; tries += 1
        return res

    # cost in bits: literal 9, reference 17; dynamic programming from the end to the start.
    # For a length l, the source kept is that of the first candidate of length >= l;
    # at equal cost, the first solution met (literal, then increasing l) is kept.
    cost = [0] * (n + 1); choice = [None] * (n + 1)
    mlist = [matches(pre + j) for j in range(n)]
    for j in range(n - 1, -1, -1):
        c = cost[j + 1] + 9; ch = None
        lo = 3
        for L, p in mlist[j]:
            hi = min(L, n - j)
            for l in range(lo, hi + 1):
                cc = cost[j + l] + 17
                if cc < c:
                    c, ch = cc, (l, p)
            if hi + 1 > lo:
                lo = hi + 1
        cost[j] = c; choice[j] = ch
    out = bytearray(); j = 0
    while j < n:
        fpos = len(out); out.append(0); flags = 0
        for bit in range(8):
            if j >= n:
                break
            ch = choice[j]
            if ch is None:
                flags |= 1 << bit; out.append(data[j]); j += 1
            else:
                l, p = ch
                ring = (START + (p - pre)) & 0xFFF
                out += bytes([ring & 0xFF, ((ring >> 4) & 0xF0) | (l - 3)])
                j += l
        out[fpos] = flags
    return bytes(out)

# ============================================================================
# Huffman contextuel
# Contextual Huffman (Climax style): one tree per previous character.
#
# Table of trees: NCTX 16-bit offsets (0 = no tree), then for each tree its leaves stored
# backwards just before the offset, and the shape of the tree in bits from the offset
# (0 = node, 1 = leaf, prefix traversal, MSB first).
# Message: [1 byte length L][L bytes of bit stream, initial context END, terminated by END].
# ============================================================================
NCTX = 0x84                  # contextes 0x00..0x83
END = 0x83                   # end of message / start context


class BitReader:
    def __init__(self, buf, pos, bit=0):
        self.buf, self.pos, self.bit = buf, pos, bit

    def rb(self):
        b = (self.buf[self.pos] >> (7 - self.bit)) & 1
        self.bit += 1
        if self.bit == 8:
            self.bit = 0; self.pos += 1
        return b


def read_trees(data, table):
    offs = struct.unpack('>%dH' % NCTX, data[table:table + 2 * NCTX])
    trees = {}
    for c, o in enumerate(offs):
        if o == 0:
            continue
        r = BitReader(data, table + o)
        leaf = [table + o - 1]

        def parse():
            if r.rb():
                v = data[leaf[0]]; leaf[0] -= 1; return v
            return (parse(), parse())
        trees[c] = parse()
    return trees


def codes_of(tree, pre=''):
    if isinstance(tree, int):
        return {tree: pre}
    d = codes_of(tree[0], pre + '0'); d.update(codes_of(tree[1], pre + '1')); return d


def all_codes(trees):
    return {c: codes_of(t) for c, t in trees.items()}


def build_tree(freqs):
    """Huffman tree from a symbol -> frequency dict (deterministic tie-break)."""
    cnt = itertools.count()
    h = [(f, next(cnt), s) for s, f in sorted(freqs.items())]
    heapq.heapify(h)
    if len(h) == 1:
        return h[0][2]
    while len(h) > 1:
        a = heapq.heappop(h); b = heapq.heappop(h)
        heapq.heappush(h, (a[0] + b[0], next(cnt), (a[2], b[2])))
    return h[0][2]


def serialize_trees(trees, region_size):
    """Offset table + trees, ready to be placed at the address of the table."""
    out = bytearray(2 * NCTX)
    out += b'\x00\x83'                       # 2 bytes present in the original after the table
    for c in range(NCTX):
        t = trees.get(c)
        if t is None:
            continue
        leaves, bits = [], []

        def walk(n):
            if isinstance(n, int):
                bits.append('1'); leaves.append(n)
            else:
                bits.append('0'); walk(n[0]); walk(n[1])
        walk(t)
        out += bytes(reversed(leaves))      # leaves read backwards from the offset
        off = len(out)
        if off > 0xFFFF:
            raise ValueError("Tree table too large")
        struct.pack_into('>H', out, 2 * c, off)
        out += _pack_bits(''.join(bits))
    if len(out) > region_size:
        raise ValueError(f"Trees too large: {len(out)} bytes for {region_size} available")
    return bytes(out)


def _pack_bits(bs):
    bs += '0' * (-len(bs) % 8)
    return int(bs, 2).to_bytes(len(bs) // 8, 'big') if bs else b''


def decode_message(buf, p, trees):
    """Returns (bytes of the message, L); bytes = None if the stream is not a valid message."""
    L = buf[p]
    seg = buf[p + 1:p + 1 + L]
    nbits = 8 * len(seg)
    bs = bin(int.from_bytes(seg, 'big') | (1 << nbits))[3:] if seg else ''
    i, prev, out = 0, END, []
    get = trees.get
    while True:
        t = get(prev)
        if t is None:
            return None, L
        while t.__class__ is tuple:
            if i >= nbits:
                return None, L
            t = t[1] if bs[i] == '1' else t[0]
            i += 1
        if t == END:
            break
        out.append(t); prev = t
    used = (i + 7) // 8
    return (bytes(out) if used == L and len(seg) == L else None), L


def encode_message(codes_bytes, codes):
    bits, prev = [], END
    for c in list(codes_bytes) + [END]:
        cd = codes.get(prev, {}).get(c)
        if cd is None:
            raise KeyError((prev, c))
        bits.append(cd); prev = c
    data = _pack_bits(''.join(bits))
    if len(data) > 255:
        raise ValueError("Message too long (> 255 compressed bytes)")
    return bytes([len(data)]) + data


def encodable(messages, codes):
    """True if all the messages (lists of bytes) can be encoded with these codes."""
    for m in messages:
        prev = END
        for c in list(m) + [END]:
            if c not in codes.get(prev, {}):
                return False
            prev = c
    return True


def trees_from_messages(messages):
    """Trees recomputed from the frequencies of (previous, next) pairs."""
    freq = {}
    for m in messages:
        prev = END
        for c in list(m) + [END]:
            d = freq.setdefault(prev, {})
            d[c] = d.get(c, 0) + 1
            prev = c
    return {c: build_tree(fr) for c, fr in freq.items()}

# ============================================================================
# Character set
# Text character set (game codes <-> readable text), shared by the dialogues and the menus.
# ============================================================================
# code -> displayed text
CHARS = {0x20: ' ', 0x2B: '!', 0x31: "'", 0x32: '(', 0x33: ')', 0x36: ',', 0x37: '-',
         0x38: '.', 0x3F: '?',
         0x2C: '"', 0x2D: '#', 0x35: '+', 0x3A: ':', 0x3B: ';', 0x3D: '=', 0x7F: '°',
         0x2E: '$', 0x2F: '%', 0x30: '&', 0x34: '*', 0x39: '/', 0x3C: '<', 0x3E: '>',
         # accented letters: slots [ \ ] ^ _ ` of the font, redrawn via fonts_script.png
         0x5B: 'é', 0x5C: 'è', 0x5D: 'ê', 0x5E: 'ë', 0x5F: 'à', 0x60: 'ç',
         0x7E: 'û',                          # former "~", unused by the game
         0x7B: 'ô',                          # former "{", unused by the game
         0x7C: 'ù',                          # former "|", unused by the game
         0x7D: 'î',                          # former "}", unused by the game
         0x40: 'â'}                          # former "@", unused by the game (fonts_script.png only)
ACCENT_CODES = {0x5B, 0x5C, 0x5D, 0x5E, 0x5F, 0x60, 0x7B, 0x7C, 0x7D, 0x7E, 0x40}   # updated by charset.py
MP_REFUSES = {'û', 'ù', 'ô', 'î', 'â'}     # letters missing from the main menu font (updated by charset.py)
for i in range(10):
    CHARS[0x21 + i] = str(i)              # 0x21..0x2A = digits 0..9 (assumption)
for c in range(0x41, 0x5B): CHARS[c] = chr(c)
for c in range(0x61, 0x7B): CHARS[c] = chr(c)
REV = {v: k for k, v in CHARS.items()}
BASE_CODE = {}      # base letter -> code of the ORIGINAL game table (filled by charset.py when it is loaded)

def codes_vers_texte(b):
    s, i = [], 0
    while i < len(b):
        c = b[i]
        if c == 0x06 and i + 1 < len(b):        # name insertion: code + parameter
            s.append('{NOM:%02X}' % b[i + 1]); i += 2; continue
        if c == 0x00:
            s.append('\n')
        elif c in CHARS:
            ch = CHARS[c]
            s.append('{' + ch + '}' if ch in '{}' else ch)
        else:
            s.append('{%02X}' % c)
        i += 1
    return ''.join(s)

TOK_TEXTE = re.compile(r'\{NOM:([0-9A-Fa-f]{2})\}|\{([0-9A-Fa-f]{2})\}|(\n)|(.)', re.S)
def texte_vers_codes(s):
    out = bytearray()
    for m in TOK_TEXTE.finditer(s):
        nom, hx, nl, ch = m.groups()
        if nom: out += bytes([0x06, int(nom, 16)])
        elif hx: out.append(int(hx, 16))
        elif nl: out.append(0x00)
        else:
            if ch not in REV:
                raise ValueError(f"Character missing from the font: {ch!r}")
            out.append(REV[ch])
    return bytes(out)
