"""Builds the Android app and checks it: python android/release.py "what is new in it"

What people get ends up in android/dist: the APK, the same app for Chromebooks, and version.json, which tells the app on their phones about it. They belong into
the release "android" on GitHub. python android/release.py --publish puts them there, and from then on every copy of the app offers the update.

The version is that of the PC, see ../looter/__init__.py. What is different on every PC stands in local.properties, which isn't in the repo:

  sdk.dir                     Google's tools for Android
  python                      a Python 3.10 with pytest, numpy 1.26 and an OpenCV 4.5. The tests run with it, because the app has these, too
  sign.store, sign.password   the key (alias "looter"), and the file with its password. Phones only take updates that are signed with the same one
  JAVA_HOME and others        in capitals: what Gradle finds in its environment"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, DIST = HERE.parent, HERE / "dist"
APK, ABOUT = DIST / "FNTD-Looter-2.apk", DIST / "version.json"          # Updater.java looks for these names
CHROMEBOOK = DIST / "FNTD-Looter-2-Chromebook.apk"                      # apart, because the second chip makes it nearly twice as large
CHIPS = {APK: ["arm64-v8a"], CHROMEBOOK: ["arm64-v8a", "x86_64"]}
REPO, RELEASE = "legomaster188/fntd-looter", "android"
VERSION = re.search(r'"(.+)"', (ROOT / "looter/__init__.py").read_text(encoding="utf-8"))[1]
OWN = dict(re.findall(r"^([\w.]+)=(.*)$", (HERE / "local.properties").read_text(encoding="utf-8").replace("\\:", ":"), re.M))
ENV = {"OPENCV_FOR_THREADS_NUM": "2", **os.environ, **{name: value for name, value in OWN.items() if name.isupper()}}
TOOLS = max((Path(OWN["sdk.dir"]) / "build-tools").iterdir(), key=lambda p: [int(n) for n in p.name.split(".")])
EXE, BAT = (".exe", ".bat") if os.name == "nt" else ("", "")

SIGNED = "c632a8a3b31d5e97dd26339c05136d336a72c10a609e88c437bf64f00704dc44"     # the SHA-256 of the key's certificate. That is no secret
MAY = {"FOREGROUND_SERVICE", "FOREGROUND_SERVICE_SPECIAL_USE", "INTERNET", "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS",
       "REQUEST_INSTALL_PACKAGES"}
NOT_IN_IT = {"windows", "mac", "ui", "updates", "watch"}                # what only a PC needs


def run(*command, **more):
    """What it says, or the end of the script if it goes wrong."""
    done = subprocess.run([str(c) for c in command], cwd=HERE, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace", **more)
    if done.returncode:
        sys.exit(f"{Path(str(command[0])).name} went wrong:\n{(done.stdout + done.stderr)[-6000:]}")
    return done.stdout + done.stderr


def must(what, right):
    print(("ok   " if right else "NO   ") + what)
    if not right:
        sys.exit(1)


def test():
    said = run(OWN["python"], "-m", "pytest", "-q", "-p", "no:cacheprovider", *sorted((ROOT / "tests").glob("test_phone_*.py")), "../tests/test_reports.py")
    result = re.findall(r"^.*\d+ passed.*$", said, re.M)[-1]              # some of pytest's plugins say something after it
    must("tests: " + result, "skipped" not in result)


def build(apk):
    DIST.mkdir(exist_ok=True)
    gradle = HERE / ("gradlew.bat" if os.name == "nt" else "gradlew")
    run(gradle, ":app:lintRelease", ":app:assembleRelease", "--console=plain", *(["-Pchromebook"] if apk == CHROMEBOOK else []),
        creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))     # else the PC is good for nothing else. The tests can't wait, they have to be in time
    must("Android's own check for mistakes", "No issues found" in (HERE / "app/build/reports/lint-results-release.txt").read_text(encoding="utf-8"))
    apk.write_bytes((HERE / "app/build/outputs/apk/release/app-release.apk").read_bytes())


def look(apk):
    """The version of the APK, once everything about it is as it should be."""
    said = run(TOOLS / f"apksigner{BAT}", "verify", "--verbose", "--print-certs", apk)
    must("signed with the right key", re.findall(r"^Signer #\d+ certificate SHA-256 digest: (\w+)$", said, re.M) == [SIGNED])

    said = run(TOOLS / f"aapt2{EXE}", "dump", "badging", apk)
    app, code, name = re.search(r"^package: name='(\S+)' versionCode='(\d+)' versionName='(\S+)'", said, re.M).groups()
    must(f"{app} {name}, number {code}, the same version as on a PC", (app, name) == ("fntd.looter", VERSION))
    chips = "".join(f" '{chip}'" for chip in CHIPS[apk])
    must(f"for Android 9 and newer, on{chips}", "\nminSdkVersion:'28'" in said and f"\nnative-code:{chips}\n" in said)
    must("asks for nothing more than it needs", {p.split(".")[-1] for p in re.findall(r"^uses-permission: name='(\S+)'", said, re.M)} == MAY)
    must("nobody can look into it with a debugger", "application-debuggable" not in said)

    said = run(TOOLS / f"aapt2{EXE}", "dump", "xmltree", apk, "--file", "AndroidManifest.xml")
    must("its libraries load where memory pages are larger, too", "pageSizeCompat(0x010106ab)=32" in said)

    open_ = lambda name: zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(apk).read(f"assets/chaquopy/{name}.imy")))
    parts = open_("app")
    modules = {Path(n).stem for n in parts.namelist() if n.startswith("looter/") and n.endswith(".pyc")}       # a .py is one that Python 3.10 can't read
    must("all of the macro is in it", modules == {p.stem for p in (ROOT / "looter").glob("*.py")} - NOT_IN_IT)
    asked = {n for m in modules for n in re.findall(r"\bcv2\.([A-Za-z_]\w*)", (ROOT / "looter" / f"{m}.py").read_text(encoding="utf-8"))}
    for chip in CHIPS[apk]:
        opencv = open_("requirements-" + (chip if len(CHIPS[apk]) > 1 else "common")).read("cv2/cv2.so")
        must(f"its OpenCV for {chip} has all that it asks for", not [n for n in asked if b"\0" + n.encode() + b"\0" not in opencv])
    reads = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in [*(ROOT / "assets").rglob("*"), ROOT / "data/nights.json"] if p.is_file() and p.stem != "icon"}
    must("and all that it reads with", reads == {n: parts.read(n) for n in parts.namelist() if n.startswith(("assets/", "data/")) and not n.endswith("/")})
    names = [n.encode() for n in {Path.home().name, os.environ.get("USERNAME", ""), os.environ.get("COMPUTERNAME", "")} if len(n) > 3]
    told = [n for n in parts.namelist() if any(re.search(rb"(?<!\w)" + re.escape(name) + rb"(?!\w)", parts.read(n), re.I) for name in names)]
    must("nothing of this PC is in it", not told)
    return int(code), name


def published():
    """The number of the version that is there now. 0 if there is none yet."""
    try:
        with urllib.request.urlopen(f"https://github.com/{REPO}/releases/download/{RELEASE}/{ABOUT.name}", timeout=30) as there:
            return json.load(there)["code"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return 0
        raise


def for_players(guide):
    """What of the guide goes onto the release's page. GitHub shows every line break of such a text as one, so the lines of a paragraph become one.
    Commands, four and more spaces in, stay as they are."""
    return re.sub(r"(?<=[^\n])\n(?!\n|#|- |\d+\. |\|| {4}) *", " ", guide.split("\n## For whoever builds it")[0])


def publish():
    about = json.loads(ABOUT.read_text(encoding="utf-8"))
    for apk, sum_ in (APK, about["sha256"]), (CHROMEBOOK, about["chromebook"]):
        must(f"{apk.name} is the one that was checked", hashlib.sha256(apk.read_bytes()).hexdigest() == sum_ and look(apk) == (about["code"], about["name"]))
    must("everybody can see its code", run("git", "branch", "-r", "--contains", about["commit"]).strip())
    must("it is newer than the one that is there", about["code"] > published())
    new = subprocess.run(["gh", "release", "view", RELEASE, "--repo", REPO], capture_output=True).returncode
    page = for_players((HERE / "README.md").read_text(encoding="utf-8"))
    page = page.replace("All of its code is here.", f"All of its code is [here](https://github.com/{REPO}/tree/{about['commit']}).")
    must("its text leads to the code of this version", about["commit"] in page)              # the tag stays where the first version was
    run("gh", "release", "create" if new else "edit", RELEASE, "--repo", REPO, *(["--target", about["commit"]] if new else []), "--title",
        "FNTD Looter 2 for Android (test)", "--notes-file", "-", "--prerelease", "--latest=false", input=page)   # PCs take their updates from the latest one
    for file in APK, CHROMEBOOK, ABOUT:                                 # in this order: nobody hears of an update that isn't there yet
        run("gh", "release", "upload", RELEASE, file, "--clobber", "--repo", REPO)
    must("it is there", published() == about["code"])


def main(news):
    must("everything is committed", not run("git", "status", "--porcelain", "--", ".", "../looter", "../assets", "../data", "../tests"))
    commit = run("git", "rev-parse", "HEAD").strip()
    test()
    for apk in APK, CHROMEBOOK:
        build(apk)
        code, name = look(apk)
    data = APK.read_bytes()
    ABOUT.write_text(json.dumps({"code": code, "name": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "news": news, "commit": commit,
                                 "chromebook": hashlib.sha256(CHROMEBOOK.read_bytes()).hexdigest()}, indent=1), encoding="utf-8")
    print(f"{APK}  {len(data) / 1e6:.0f} MB")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    publish() if sys.argv[1] == "--publish" else main(sys.argv[1])
