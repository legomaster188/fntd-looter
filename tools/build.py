"""Builds what people download, into dist/.

  python tools/build.py

On Windows that is FNTD-Looter-2.exe, which runs as it is, and FNTD-Looter-2-Setup.exe, which installs it (needs Inno
Setup 6). On a Mac it is a zip with the app, for the kind of chip that Mac has. Everything is made in a clean Python
environment of its own in build/, so nothing else from this computer ends up inside."""
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD, DIST, NAME = ROOT / "build", ROOT / "dist", "FNTD Looter 2"
VERSION = re.search(r'"(.+)"', (ROOT / "looter" / "__init__.py").read_text())[1]
MAC = sys.platform == "darwin"
ABOUT = """VSVersionInfo(ffi=FixedFileInfo(filevers=({n}, 0), prodvers=({n}, 0)), kids=[
  StringFileInfo([StringTable("040904B0", [StringStruct("FileDescription", "{name}"), StringStruct("ProductName", "{name}"),
    StringStruct("FileVersion", "{version}"), StringStruct("ProductVersion", "{version}")])]),
  VarFileInfo([VarStruct("Translation", [1033, 1200])])])"""


def run(*command):
    subprocess.run([str(c) for c in command], cwd=ROOT, check=True)


def clean_python():
    """A Python with only what the app needs."""
    folder = BUILD / "python"
    python = folder / ("bin/python" if MAC else "Scripts/python.exe")
    if not python.exists():
        venv.create(folder, with_pip=True, symlinks=MAC)
    run(python, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", "requirements.txt", "pyinstaller==6.17.0")
    for video in folder.rglob("opencv_videoio_ffmpeg*.dll"):               # 28 MB for reading videos
        video.unlink()
    return python


def app(python, kind, out):
    """kind: onefile or onedir."""
    extra = ["--osx-bundle-identifier", "io.github.legomaster188.fntd-looter-2"] if MAC else \
            ["--version-file", BUILD / "about.txt"]
    run(python, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--windowed", f"--{kind}",
        "--name", NAME, "--icon", ROOT / "assets" / ("icon.icns" if MAC else "icon.ico"),
        "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets", "--add-data", f"{ROOT / 'data'}{os.pathsep}data",
        "--distpath", out, "--workpath", BUILD / "work", "--specpath", BUILD, *extra, ROOT / "app.py")


def windows(python):
    numbers = ", ".join(VERSION.split("."))
    (BUILD / "about.txt").write_text(ABOUT.format(n=numbers, version=VERSION, name=NAME), encoding="utf-8")
    app(python, "onefile", BUILD / "single")
    shutil.copy(BUILD / "single" / f"{NAME}.exe", DIST / "FNTD-Looter-2.exe")
    app(python, "onedir", BUILD / "folder")
    places = [Path(os.environ["LOCALAPPDATA"]) / "Programs", Path(os.environ["ProgramFiles(x86)"])]
    inno = next(p for p in (place / "Inno Setup 6" / "ISCC.exe" for place in places) if p.exists())
    run(inno, "/Q", f"/DVersion={VERSION}", ROOT / "tools" / "setup.iss")


def oldest_macos(bundle):
    """The oldest macOS that every part inside runs on."""
    needs = [(11, 0)]
    for path in bundle.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.read_bytes()[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
            told = subprocess.run(["otool", "-l", path], capture_output=True, text=True).stdout
            needs += [tuple(map(int, v.split("."))) for v in
                      re.findall(r"(?:\bminos|LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version) ([\d.]+)", told)]
    return ".".join(map(str, max(needs)))


def mac(python):
    app(python, "onedir", BUILD / "folder")
    bundle = BUILD / "folder" / f"{NAME}.app"
    info = bundle / "Contents" / "Info.plist"
    about = plistlib.loads(info.read_bytes())
    about.update(CFBundleShortVersionString=VERSION, CFBundleVersion=VERSION, LSMinimumSystemVersion=oldest_macos(bundle))
    print("needs macOS", about["LSMinimumSystemVersion"])
    info.write_bytes(plistlib.dumps(about))
    run("codesign", "--force", "--deep", "--sign", "-", bundle)
    chip = "Apple-chip" if platform.machine() == "arm64" else "Intel"
    run("ditto", "-c", "-k", "--keepParent", bundle, DIST / f"FNTD-Looter-2-Mac-{chip}.zip")


if __name__ == "__main__":
    DIST.mkdir(exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    (mac if MAC else windows)(clean_python())
    for made in sorted(p for p in DIST.iterdir() if p.is_file()):
        print(f"{made.name}: {made.stat().st_size / 1e6:.1f} MB")
