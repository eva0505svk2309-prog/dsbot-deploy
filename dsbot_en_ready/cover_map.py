"""Сопоставление рубрик с файлами обложек (восстанавливается после генерации)."""
import os, glob
BASE = os.path.dirname(os.path.abspath(__file__))
COVERS = os.path.join(BASE,"covers")
MAP = {}
if os.path.isdir(COVERS):
    for f in glob.glob(os.path.join(COVERS,"*.png")) + glob.glob(os.path.join(COVERS,"*.jpeg")) + glob.glob(os.path.join(COVERS,"*.jpg")):
        MAP[os.path.splitext(os.path.basename(f))[0]] = f
