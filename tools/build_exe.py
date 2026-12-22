"""Builds dist/FNTD Looter 2/ (a folder with the exe, assets and data) with PyInstaller."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sep = ";"
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--name", "FNTD Looter 2",
                "--collect-data", "customtkinter",
                "--add-data", f"{ROOT / 'assets'}{sep}assets", "--add-data", f"{ROOT / 'data'}{sep}data",
                str(ROOT / "app.py")], cwd=ROOT, check=True)
print("built:", ROOT / "dist" / "FNTD Looter 2")
