"""Builds the phone test, with Google's build tools alone: python android/phone-test/build.py

This app is only for finding out what the game looks like on a phone and whether an app can tap in it. It isn't the macro.
The tools are expected in E:/Android/Sdk, or where ANDROID_HOME says. The APK ends up in dist/, beside this file."""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import cv2

HERE = Path(__file__).resolve().parent
SDK = Path(os.environ.get("ANDROID_HOME", "E:/Android/Sdk"))
ANDROID = SDK / "platforms/android-36/android.jar"
KEY = SDK.parent / "user/phone-test.keystore"        # only for this test. Not in the project, so that it never gets published
EXE = ".exe" if os.name == "nt" else ""


def run(*command):
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"{Path(str(command[0])).name} failed:\n{done.stdout}{done.stderr}")
    return done.stdout + done.stderr


def build(app: Path, name: str, icon=HERE.parent.parent / "assets/icon.png") -> Path:
    tools = max((SDK / "build-tools").iterdir(), key=lambda p: [int(n) for n in p.name.split(".")])
    out, apk = app / "build", app / "dist" / f"{name}.apk"
    shutil.rmtree(out, ignore_errors=True)
    for folder in out / "res/mipmap-xxxhdpi", out / "gen", out / "classes", apk.parent:
        folder.mkdir(parents=True, exist_ok=True)

    cv2.imwrite(str(out / "res/mipmap-xxxhdpi/icon.png"),
                cv2.resize(cv2.imread(str(icon), cv2.IMREAD_UNCHANGED), (192, 192), interpolation=cv2.INTER_AREA))
    packed = []
    for i, res in enumerate(p for p in (out / "res", app / "res") if p.is_dir()):
        packed.append(out / f"res{i}.zip")
        run(tools / f"aapt2{EXE}", "compile", "--dir", res, "-o", packed[-1])
    assets = ["-A", app / "assets"] if (app / "assets").is_dir() else []
    run(tools / f"aapt2{EXE}", "link", "-I", ANDROID, "--manifest", app / "AndroidManifest.xml", "--java", out / "gen", *assets,
        "-o", out / "base.apk", *packed)

    sources = [*(app / "src").rglob("*.java"), *(out / "gen").rglob("*.java")]
    said = run("javac", "--release", "17", "-encoding", "UTF-8", "-Xlint:deprecation", "-classpath", ANDROID, "-d", out / "classes", *sources)
    print(said, end="")
    with zipfile.ZipFile(out / "classes.jar", "w") as z:
        for f in (out / "classes").rglob("*.class"):
            z.write(f, f.relative_to(out / "classes"))
    run("java", "-cp", tools / "lib/d8.jar", "com.android.tools.r8.D8", "--release", "--min-api", "30", "--lib", ANDROID,
        "--output", out, out / "classes.jar")
    with zipfile.ZipFile(out / "base.apk", "a", zipfile.ZIP_DEFLATED) as z:
        z.write(out / "classes.dex", "classes.dex")

    if not KEY.exists():
        run("keytool", "-genkeypair", "-keystore", KEY, "-storepass", "android", "-keypass", "android", "-alias", "test", "-keyalg", "RSA",
            "-keysize", "2048", "-validity", "10000", "-dname", "CN=Looter phone test")
    run(tools / f"zipalign{EXE}", "-P", "16", "-f", "4", out / "base.apk", out / "aligned.apk")
    run("java", "-jar", tools / "lib/apksigner.jar", "sign", "--ks", KEY, "--ks-pass", "pass:android", "--ks-key-alias", "test",
        "--out", apk, out / "aligned.apk")
    print(run("java", "-jar", tools / "lib/apksigner.jar", "verify", "--print-certs", apk).splitlines()[0])
    print(f"{apk}  {apk.stat().st_size / 1024:.0f} KB")
    return apk


if __name__ == "__main__":
    build(HERE, "FNTD-Looter-phone-test")
