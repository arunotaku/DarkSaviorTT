"""xdelta patch (VCDIFF format, RFC 3284) written and read back without any dependency.

The patch is computed sector by sector (2352 bytes) between the original US dump and the translated track 1:
identical sectors are copied from the dump (COPY), the others are stored as they are (ADD). There is no
compression: the patch is as big as the modified sectors. The result can be applied with xdelta3,
xdeltaUI, Delta Patcher... (default code table instructions, no secondary compression).

Windows of 445 sectors (about 1 MB): the part of the dump read by a window is the one at the same
position as the window in the target, so COPY addresses are relative to the window.
"""
import hashlib
import os

SECTEUR = 2352
FENETRE = 445 * SECTEUR
ENTETE = b'\xd6\xc3\xc4\x00\x00'          # "VCD", version 0, no secondary compression or custom table
OP_ADD, OP_COPY = 1, 19                   # default table: ADD size 0, COPY (mode 0) size 0 (= size apart)


def _varint(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append(0x80 | (n & 0x7F))
        n >>= 7
    return bytes(reversed(out))


def _lire_varint(b, i):
    n = 0
    while True:
        c = b[i]
        i += 1
        n = (n << 7) | (c & 0x7F)
        if not c & 0x80:
            return n, i


def _fenetre(cible, source, position):
    """A VCDIFF window for the bytes of `cible` (at `position`), with `source` (same positions in the dump).
    Returns (bytes of the window, number of bytes stored)."""
    data, inst, addr = bytearray(), bytearray(), bytearray()
    stockes = 0
    pos, n = 0, len(cible)
    commun = min(len(cible), len(source))
    while pos < n:
        fin = min(pos + SECTEUR, n)
        ident = fin <= commun and cible[pos:fin] == source[pos:fin]
        # extend the range of sectors of the same kind
        while fin < n:
            f2 = min(fin + SECTEUR, n)
            if (f2 <= commun and cible[fin:f2] == source[fin:f2]) != ident:
                break
            fin = f2
        if ident:
            inst += bytes([OP_COPY]) + _varint(fin - pos)
            addr += _varint(pos)
        else:
            inst += bytes([OP_ADD]) + _varint(fin - pos)
            data += cible[pos:fin]
            stockes += fin - pos
        pos = fin
    delta = (_varint(n) + b'\x00' + _varint(len(data)) + _varint(len(inst)) + _varint(len(addr))
             + bytes(data) + bytes(inst) + bytes(addr))
    if source:
        entete = b'\x01' + _varint(len(source)) + _varint(position)
    else:
        entete = b'\x00'
    return entete + _varint(len(delta)) + delta, stockes


def creer(source, cible, sortie, progression=None):
    """Writes the patch `sortie`. Returns (bytes stored in the patch, size of the patch)."""
    stockes = 0
    tmp = sortie + '.tmp'
    with open(source, 'rb') as fs, open(cible, 'rb') as fc, open(tmp, 'wb') as fo:
        fo.write(ENTETE)
        fc.seek(0, 2)
        total = fc.tell()
        fc.seek(0)
        pos = 0
        while pos < total:
            c = fc.read(FENETRE)
            s = fs.read(len(c))
            w, st = _fenetre(c, s, pos)
            fo.write(w)
            stockes += st
            pos += len(c)
            if progression:
                progression(pos / total)
        taille = fo.tell()
    os.replace(tmp, sortie)
    return stockes, taille


def _fenetres(patch):
    """Reads a patch made by `creer`: yields (source position, source length, target length, data, inst, addr)."""
    if patch[:5] != ENTETE:
        raise ValueError('unsupported patch (only patches created by DS Trad can be read back)')
    i = 5
    while i < len(patch):
        ind = patch[i]
        i += 1
        if ind not in (0, 1):
            raise ValueError('unsupported window')
        sl = sp = 0
        if ind & 1:
            sl, i = _lire_varint(patch, i)
            sp, i = _lire_varint(patch, i)
        ln, i = _lire_varint(patch, i)
        fin = i + ln
        lc, i = _lire_varint(patch, i)
        i += 1                                   # indicateur de compression : 0
        ld, i = _lire_varint(patch, i)
        li, i = _lire_varint(patch, i)
        la, i = _lire_varint(patch, i)
        yield sp, sl, lc, patch[i:i + ld], patch[i + ld:i + ld + li], patch[i + ld + li:i + ld + li + la]
        i = fin


def _appliquer_fenetre(src, lc, data, inst, addr):
    out = bytearray()
    i = j = k = 0
    while i < len(inst):
        op = inst[i]
        i += 1
        taille, i = _lire_varint(inst, i)
        if op == OP_ADD:
            out += data[j:j + taille]
            j += taille
        elif op == OP_COPY:
            a, k = _lire_varint(addr, k)
            out += src[a:a + taille]
        else:
            raise ValueError('unsupported instruction')
    if len(out) != lc:
        raise ValueError('inconsistent window')
    return bytes(out)


def appliquer(source, patch, sortie):
    """Applies a patch created by `creer` (used to check the result, or to rebuild the track)."""
    p = open(patch, 'rb').read()
    tmp = sortie + '.tmp'
    with open(source, 'rb') as fs, open(tmp, 'wb') as fo:
        for sp, sl, lc, data, inst, addr in _fenetres(p):
            fs.seek(sp)
            fo.write(_appliquer_fenetre(fs.read(sl), lc, data, inst, addr))
    os.replace(tmp, sortie)


def verifier(source, patch, cible):
    """True if the patch applied to the dump gives exactly `cible` (SHA-1 comparison, no temporary file)."""
    p = open(patch, 'rb').read()
    h1, h2 = hashlib.sha1(), hashlib.sha1()
    with open(source, 'rb') as fs, open(cible, 'rb') as fc:
        for sp, sl, lc, data, inst, addr in _fenetres(p):
            fs.seek(sp)
            h1.update(_appliquer_fenetre(fs.read(sl), lc, data, inst, addr))
        while True:
            c = fc.read(1 << 22)
            if not c:
                break
            h2.update(c)
    return h1.digest() == h2.digest()
