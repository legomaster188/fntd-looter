"""Builds what people download, into dist/.

  python tools/build.py
  python tools/build.py older     on an Intel Mac, with Python 3.12: the app for macOS 10.15 and 11

On Windows that is FNTD-Looter-2-Setup.exe, which installs it (needs Inno Setup 6.7 and Microsoft's C++ build tools). On a Mac
it is a zip with the app, for the kind of chip that Mac has. Everything is made in a clean Python environment of its own in
build/, so nothing else from this computer ends up inside."""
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
OLDER = "older" in sys.argv[1:]                          # made of older parts, for Macs that can't get macOS 12
OLDEST = "10.15" if OLDER else "12.0"                    # macOS, for the Mac app
NEEDS = "tools/older-macs.txt" if OLDER else "requirements.txt"
ABOUT = """VSVersionInfo(ffi=FixedFileInfo(filevers=({n}, 0), prodvers=({n}, 0)), kids=[
  StringFileInfo([StringTable("040904B0", [StringStruct("FileDescription", "{name}"), StringStruct("ProductName", "{name}"),
    StringStruct("CompanyName", "legomaster188"), StringStruct("Comments", "https://github.com/legomaster188/fntd-looter"),
    StringStruct("InternalName", "{name}"), StringStruct("OriginalFilename", "{name}.exe"),
    StringStruct("FileVersion", "{version}"), StringStruct("ProductVersion", "{version}")])]),
  VarFileInfo([VarStruct("Translation", [1033, 1200])])])"""


def run(*command):
    subprocess.run([str(c) for c in command], cwd=ROOT, check=True)


def clean_python():
    """A Python with only what the app needs. It is a new one every time: whatever pip finds in an old one, it leaves as it is."""
    folder = BUILD / "python"
    python = folder / ("bin/python" if MAC else "Scripts/python.exe")
    venv.create(folder, clear=True, with_pip=True, symlinks=MAC)
    pip, needs = [python, "-m", "pip", "--disable-pip-version-check", "-q"], ["-r", NEEDS, "pyinstaller==6.17.0"]
    if MAC:                                                                # by itself pip takes the ones for this macOS
        wheels = BUILD / "wheels"
        run(*pip, "download", "-d", wheels, "--only-binary=:all:", "--platform",
            f"macosx_{OLDEST.replace('.', '_')}_{platform.machine()}", *needs)
        run(*pip, "install", "--no-index", "--find-links", wheels, *needs)
    else:                      # the start of the exe is compiled here: virus scanners know the ready-made one from other people's
        os.environ["PYINSTALLER_COMPILE_BOOTLOADER"] = "1"
        run(*pip, "install", "--no-cache-dir", "--no-binary", "pyinstaller", *needs)    # its cache may have one made without that
    for video in folder.rglob("opencv_videoio_ffmpeg*.dll"):               # 28 MB for reading videos
        video.unlink()
    return python


def app(python, out):
    """A folder with the app. On Windows every version has one of its own for its parts, so putting a newer one next to it can't
    break the one that is there."""
    extra = ["--osx-bundle-identifier", "io.github.legomaster188.fntd-looter-2"] if MAC else \
            ["--version-file", BUILD / "about.txt", "--contents-directory", f"_internal-{VERSION}"]
    run(python, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--windowed", "--onedir",
        "--name", NAME, "--icon", ROOT / "assets" / ("icon.icns" if MAC else "icon.ico"),
        "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets", "--add-data", f"{ROOT / 'data'}{os.pathsep}data",
        "--distpath", out, "--workpath", BUILD / "work", "--specpath", BUILD, *extra, ROOT / "app.py")


def about(version=VERSION):
    """What Windows shows about the exe. It wants four numbers there, and a version like 2.1 has only two."""
    numbers = ", ".join((version.split(".") + ["0", "0"])[:3])
    return ABOUT.format(n=numbers, version=version, name=NAME)


def windows(python):
    (BUILD / "about.txt").write_text(about(), encoding="utf-8")
    app(python, BUILD / "folder")
    places = [Path(os.environ["LOCALAPPDATA"]) / "Programs", Path(os.environ["ProgramFiles(x86)"])]
    inno = next(p for p in (place / "Inno Setup 6" / "ISCC.exe" for place in places) if p.exists())
    run(inno, "/Q", f"/DVersion={VERSION}", ROOT / "tools" / "setup.iss")


def check_age(bundle):
    """Every part inside says which macOS it needs. None may need a newer one than the app says it does."""
    limit, wrong = tuple(map(int, OLDEST.split("."))), []
    for path in bundle.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.read_bytes()[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
            told = subprocess.run(["otool", "-l", path], capture_output=True, text=True).stdout
            for needs in re.findall(r"(?:\bminos|LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version) ([\d.]+)", told):
                if tuple(map(int, needs.split("."))) > limit:
                    wrong.append(f"{path.relative_to(bundle)} needs macOS {needs}")
    if wrong:
        sys.exit("\n".join(wrong))


def mac(python):
    app(python, BUILD / "folder")
    bundle = BUILD / "folder" / f"{NAME}.app"
    check_age(bundle)
    info = bundle / "Contents" / "Info.plist"
    about = plistlib.loads(info.read_bytes())
    about.update(CFBundleShortVersionString=VERSION, CFBundleVersion=VERSION, LSMinimumSystemVersion=OLDEST)
    info.write_bytes(plistlib.dumps(about))
    run("codesign", "--force", "--deep", "--sign", "-", bundle)
    chip = "Apple-chip" if platform.machine() == "arm64" else "Intel"
    run("ditto", "-c", "-k", "--keepParent", bundle, DIST / f"FNTD-Looter-2-{'Older-' if OLDER else ''}Mac-{chip}.zip")


if __name__ == "__main__":
    DIST.mkdir(exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    (mac if MAC else windows)(clean_python())
    for made in sorted(p for p in DIST.iterdir() if p.is_file()):
        print(f"{made.name}: {made.stat().st_size / 1e6:.1f} MB")
