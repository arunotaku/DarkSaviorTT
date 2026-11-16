"""DS Trad: graphical interface of dstrad (double-click, or DS Trad.bat to see the errors)."""
import os
import sys

sys.dont_write_bytecode = True
racine = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, racine)

from python import gui

sys.exit(gui.main(racine))
