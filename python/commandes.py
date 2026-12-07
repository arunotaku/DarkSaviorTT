"""Commands: extract (reference + project export), generate, check, and the detailed commands.

Generation: the reference disc is built once in memory; each part of the game reads the project and
prepares its changes in memory; the memoire module places what has to be placed and fixes the pointers;
everything is written at once at the end. Nothing is written if there is an error. "check" does
everything except the writing.
"""
import os
import shutil

from . import charset, images, polices, textes, xdelta
from . import memoire as M
from . import reference as R
from .memoire import Rom
from .projet import Erreur, Journal, octets
from .socle import Disque


# ============================================================================
# Generation
# ============================================================================
class Preparation:
    """Prepares all the changes of a ROM in memory, from a project."""

    def __init__(self, disque, projet, journal):
        self.disque, self.projet, self.j = disque, projet, journal
        self.rom = Rom(disque)
        self.mem = M.Memoire(self.rom, journal)
        self.sources = textes.toutes()
        charset.appliquer(projet, journal)

    def executer(self):
        j, rom, mem = self.j, self.rom, self.mem
        if not os.path.isdir(self.projet):
            j.section('Project')
            j.erreur(f'Project folder not found: {self.projet} (run EXTRACT FROM... first)')
            return False
        for s in self.sources:
            j.section(s.titre)
            try:
                s.lire_reference(rom)
                s.charger(self.projet, j)
                s.charge = True
            except Erreur as ex:
                j.erreur(str(ex))
                continue
            try:
                s.preparer(rom, mem, j)
            except Erreur as ex:
                j.erreur(str(ex))
        j.section('Fonts')
        presentes = polices.importer(rom, mem, self.projet, j)
        dlg = self.sources[0]
        if dlg.charge and not presentes and dlg.utilise_accents():
            j.attention("The text contains accents but fonts_script.png is missing: they will display badly.")
        images.importer(rom, mem, self.projet, j)
        j.section('Memory layout')
        if j.a_des_erreurs:
            j.info('Layout not computed: fix the errors above first.')
            return False
        if not mem.placer():
            return False
        for b in sorted(mem.blocs, key=lambda b: b.ordre):
            if b.deplace:
                j.ok(f'{b.nom}: {octets(len(b.donnees))} bytes, moved to "{b.zone.nom}" '
                     f'(RAM {b.ram:#x})')
        mem.tableau()
        return True


def _ecrire_sortie(prep, out_t1, j):
    j.section('Writing')
    noms = prep.rom.appliquer()
    j.ok('Modified files: ' + (', '.join(n.split('/')[-1] for n in noms) if noms else 'none'))
    tmp = out_t1 + '.tmp'
    try:
        prep.disque.save(tmp)
        os.replace(tmp, out_t1)
    except OSError as ex:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise Erreur(f"Cannot write {out_t1} ({ex.strerror}).\n"
                     f"The file is probably open in the emulator (Ymir...): close the game "
                     f"or the emulator, then generate again.")
    j.ok(f'Image written: {out_t1} ({prep.disque.secteurs_ecrits} sectors rewritten)')


def generer(root, verification=False, ecrire=None, xdelta_vers=None, chemins=None):
    """ecrire : function receiving each log line (GUI).
    xdelta_vers : .xdelta file to create after the generation (base: original USA or Europe dump).
    chemins : {'US1', 'JP1', 'JP2'} dump paths (GUI, US1 = USA or Europe track 1); without them, dumps of
    the tool folder."""
    j = Journal(ecrire)
    try:
        j.section('Reference')
        ref = R.construire(root, j, chemins)
        j.ok(f'Reference disc ready ({ref.mode})')
        prep = Preparation(ref.disque, os.path.join(root, R.PROJ), j)
        ok = prep.executer()
        if verification:
            j.bilan('Check (no ROM written)')
            return 0 if ok and not j.a_des_erreurs else 1
        if not ok or j.a_des_erreurs:
            j.bilan('Generation cancelled, no ROM written')
            return 1
        out = os.path.join(root, R.OUT_DIR)
        os.makedirs(out, exist_ok=True)
        _ecrire_sortie(prep, R.t1(out, R.OUT_NAME), j)
        dst2 = R.t2(out, R.OUT_NAME)
        if ref.piste2:                    # no track 2 without a Japanese dump (or the US audio track)
            if not os.path.exists(dst2) or os.path.getsize(dst2) != os.path.getsize(ref.piste2):
                j.info('Copying the audio track to the output folder (once)...')
                shutil.copyfile(ref.piste2, dst2)
        elif os.path.exists(dst2):
            j.attention(f'{os.path.basename(dst2)}: left over from an earlier generation, ignored by the cue.')
        R.ecrire_cue(R.cue(out, R.OUT_NAME), f'{R.OUT_NAME} (Track 1).bin',
                     f'{R.OUT_NAME} (Track 2).bin' if ref.piste2 else None, ref.index)
        j.ok(f'Ready: {R.cue(out, R.OUT_NAME)}')
        if xdelta_vers:
            _creer_xdelta(ref.us1, root, xdelta_vers, j)
        j.bilan('Generation finished')
        return 1 if j.a_des_erreurs else 0
    except Erreur as ex:
        j.erreur(str(ex))
        j.bilan('Generation cancelled, no ROM written')
        return 1


def _creer_xdelta(source, root, destination, j):
    """xdelta patch (VCDIFF): original USA or Europe dump (track 1) -> output track 1."""
    j.section('xdelta')
    try:
        cible = R.t1(os.path.join(root, R.OUT_DIR), R.OUT_NAME)
        if not os.path.exists(cible):
            raise Erreur('No ROM generated in the output folder: run GENERATE first.')
        j.info(f'Source: {source}\nTarget: {cible}')
        nb, taille = xdelta.creer(source, cible, destination, lambda pc: None)
        j.ok(f'Patch written: {destination} ({octets(taille)} bytes, {octets(nb)} bytes copied from the '
             f'translated ROM)')
        j.info('Check: applying the patch to the original dump...')
        if xdelta.verifier(source, destination, cible):
            j.ok('The patch recreates the translated track 1 exactly')
        else:
            j.erreur('The patch does not recreate the translated track 1 (do not distribute it)')
        nom = {'us': R.US1, 'eu': R.EU1}.get(R.famille_fichier(source), os.path.basename(source))
        j.info(f'Apply this patch only to "{nom}" (original dump): it does not work on the other versions.')
    except (Erreur, OSError) as ex:
        j.erreur(str(ex))


def creer_xdelta(root, destination, ecrire=None, chemins=None):
    j = Journal(ecrire)
    us1 = (chemins or {}).get('US1') or R.chemins_par_defaut(root)['US1']
    if not os.path.exists(us1):
        j.erreur(f'Original USA or Europe dump not found: {us1}')
    else:
        _creer_xdelta(us1, root, destination, j)
    j.bilan('xdelta finished')
    return 1 if j.a_des_erreurs else 0


def importer(binpath, projet, outpath, jp_bin=None, jp_audio=None):
    """Detailed (old) command: starts from any BIN (original USA / Europe or reference)."""
    j = Journal()
    try:
        if jp_audio and not jp_bin:
            raise Erreur("--jp-audio also needs --jp (Japanese track 1, to read the position of the music)")
        j.section('Source image')
        disque = Disque(binpath)
        prep = Preparation(disque, projet, j)
        ok = prep.executer()
        if not ok or j.a_des_erreurs:
            j.bilan('Import cancelled, no image written')
            return 1
        jp = Disque(jp_bin) if jp_bin else None
        if jp:
            j.section('Japanese version')
            p004 = prep.rom.travail(M.P004)
            if R.patch_icon(p004, prep.rom.original(M.P004), jp.read_file(M.P004)):
                j.ok("Cigarette pack inventory icon restored")
            else:
                j.attention("Inventory icon not restored (unexpected data)")
        j.section('Writing')
        prep.rom.appliquer()
        if jp:
            R.restaurer_cartes(disque, jp, j)
        if jp_audio:
            index = R.pointer_musiques(disque, jp)
            disque.save(outpath)
            outcue = os.path.splitext(outpath)[0] + '.cue'
            R.ecrire_cue(outcue, os.path.basename(outpath), os.path.basename(jp_audio), index)
            j.ok(f"Music: {len(index)} tracks pointed to the Japanese audio. Cue written: {outcue}")
            j.info(f"copy {os.path.basename(jp_audio)} to the same folder as the image")
        else:
            disque.save(outpath)
            _cue_a_cote(binpath, outpath, j)
        j.ok(f'Image written: {outpath}')
        j.bilan('Import finished')
        return 0
    except Erreur as ex:
        j.erreur(str(ex))
        j.bilan('Import cancelled')
        return 1


def _cue_a_cote(binpath, outpath, j):
    """Creates a .cue next to the translated image (the original audio track 2 is reused)."""
    folder = os.path.dirname(os.path.abspath(binpath))
    cues = [c for c in os.listdir(folder) if c.lower().endswith('.cue')]
    if not cues:
        j.attention("No .cue found next to the original BIN: create it by hand"); return
    cue = open(os.path.join(folder, cues[0]), encoding='latin-1').read()
    cue = cue.replace(os.path.basename(binpath), os.path.basename(outpath))
    outcue = os.path.splitext(outpath)[0] + '.cue'
    open(outcue, 'w', encoding='latin-1', newline='').write(cue)
    j.ok(f"Cue written: {outcue} (copy the audio track 2 to the same folder as the image)")


# ============================================================================
# Extraction
# ============================================================================
def exporter(disque, projet, j):
    """Creates / updates the project files without losing the translations already entered."""
    rom = Rom(disque)
    charset.appliquer(projet, j)
    for s in textes.toutes():
        j.section(s.titre)
        s.lire_reference(rom)
        if s.json:
            os.makedirs(projet, exist_ok=True)
        s.exporter(projet, j)
    j.section('Fonts')
    polices.exporter(rom, projet, j)
    j.section('Images')
    images.exporter(rom, projet, j)


def extraire(root, ecrire=None, chemins=None):
    """chemins : {'US1', 'JP1', 'JP2'} chosen in the GUI, US1 = USA or Europe track 1 (otherwise dumps of
    the tool folder)."""
    j = Journal(ecrire)
    try:
        j.section('Reference')
        ref = R.construire(root, j, chemins)
        j.ok(f'Reference disc ready ({ref.mode})')
        exporter(ref.disque, os.path.join(root, R.PROJ), j)
        j.bilan('Extraction finished')
        return 0
    except Erreur as ex:
        j.erreur(str(ex))
        j.bilan('Extraction interrupted')
        return 1


def exporter_bin(binpath, projet):
    j = Journal()
    try:
        exporter(Disque(binpath), projet, j)
        j.bilan('Export finished')
        return 0
    except Erreur as ex:
        j.erreur(str(ex))
        j.bilan('Export interrupted')
        return 1
