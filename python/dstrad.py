#!/usr/bin/env python3
r"""dstrad: command line of the Dark Savior (Saturn) translation tool.

The graphical interface (DS Trad.bat) does the same things; this is the command line version.
Run from the tool folder:
  python python\dstrad.py extract    builds the reference disc in memory, then exports the ASSETS folder
  python python\dstrad.py generate   generates the translated ROM (out\) from the dumps and ASSETS
  python python\dstrad.py check      checks the project (texts, fonts, images, space) without writing anything

Detailed commands:
  python python\dstrad.py export  <track1.bin> <project_folder>
  python python\dstrad.py import  <track1.bin> <project_folder> <translated_track1.bin>
         [--jp <JP_track1.bin>]         restores the cigarette pack (3D model)
         [--jp-audio <JP_track2.bin>]   uses the Japanese audio track (songs)

The export can be run again at any time: translations already entered are kept.
"""
import os
import sys

sys.dont_write_bytecode = True
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)


def main(a):
    from python.projet import configurer_console
    from python import commandes
    configurer_console()
    if a == ['extract']:
        return commandes.extraire(RACINE)
    if a == ['generate']:
        return commandes.generer(RACINE)
    if a == ['check']:
        return commandes.generer(RACINE, verification=True)
    if len(a) == 3 and a[0] == 'export':
        return commandes.exporter_bin(a[1], a[2])
    if len(a) >= 4 and a[0] == 'import':
        opts = {'--jp': None, '--jp-audio': None}
        rest = a[4:]
        while rest:
            k = rest.pop(0)
            if k not in opts or not rest:
                print(__doc__); return 2
            opts[k] = rest.pop(0)
        return commandes.importer(a[1], a[2], a[3], opts['--jp'], opts['--jp-audio'])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
