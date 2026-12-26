"""The app's own Java code, run on this computer with stand-ins for Android (java/android.txt). java/Check.java has the checks."""
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import phone

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "android" / "app" / "src" / "main" / "java" / "fntd" / "looter"
CHECKS = re.findall(r"^    static void ([a-z]\w+)\(\)", (HERE / "java" / "Check.java").read_text(encoding="utf-8").split("// ---- the bar\n")[1], re.M)
WITH = {**dict.fromkeys(("theBar", "goesOnByItself"), "-Dslow=true"),               # there Python takes its time
        "onAXiaomi": "-Dmaker=Xiaomi", "onAOnePlus": "-Dmaker=OnePlus", "onAnHonor": "-Dmaker=HONOR", "onATecno": "-Dmaker=TECNO MOBILE LIMITED",
        "oldListComing": "-Dsdk=31", "oldListLeaving": "-Dsdk=31",
        **{name: "-Dsdk=28" for name in CHECKS if name.startswith("android9")}, "android11": "-Dsdk=30"}


def tool(name):
    """java or javac: the one of JAVA_HOME, else the one there is."""
    own = Path(os.environ.get("JAVA_HOME", "")) / "bin" / name
    return shutil.which(str(own)) or shutil.which(name)


def json_library():
    """Android has org.json built in. Gradle has it, too, once the app was built."""
    here = HERE.parent / "android" / "local.properties"
    own = re.findall(r"^GRADLE_USER_HOME=(.+)$", here.read_text(encoding="utf-8").replace("\\:", ":"), re.M) if here.exists() else []
    for home in (*own, os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle")):
        for found in Path(home).glob("caches/modules-2/files-2.1/org.json/json/*/*/json-*.jar"):
            return found


@pytest.fixture(scope="module")
def results(request, tmp_path_factory):
    """What each check says that was asked for. They mostly wait, so some of them run at the same time."""
    library = json_library()
    if not tool("javac") or not library:
        pytest.skip("needs a JDK 17 or newer, and the app has to be built once")
    home = tmp_path_factory.mktemp("java")
    for part in (HERE / "java" / "android.txt").read_text(encoding="utf-8").split("\n//// ")[1:]:
        name, code = part.split("\n", 1)
        (home / "from" / name).parent.mkdir(parents=True, exist_ok=True)
        (home / "from" / name).write_text(code, encoding="utf-8")
    sources = [*(home / "from").rglob("*.java"), *APP.glob("*.java"), HERE / "java" / "Check.java"]
    (home / "files").write_text("\n".join(f'"{path.as_posix()}"' for path in sources), encoding="utf-8")
    subprocess.run([tool("javac"), "-encoding", "UTF-8", "-nowarn", "-cp", str(library), "-d", str(home / "to"), f"@{home / 'files'}"], check=True)
    with phone.on_android(home) as app:
        app.phone.begin(phone.Bridge(phone.Shown("calm")), "", thread=False)
        settings = app.phone.settings()

    def run(name):
        folder = home / name
        folder.mkdir()
        (folder / "settings.json").write_text(settings, encoding="utf-8")
        try:
            done = subprocess.run([tool("java"), "-Xmx400m", "-Dstdout.encoding=UTF-8", *filter(None, [WITH.get(name)]), "-cp",
                                   os.pathsep.join([str(home / "to"), str(library)]), "fntd.looter.Check", name, str(folder)], capture_output=True, text=True, encoding="utf-8", timeout=90)
        except subprocess.TimeoutExpired as ex:
            return f"it didn't end: {ex.output}"
        return done.stdout + done.stderr

    asked = [item.callspec.params["name"] for item in request.session.items if getattr(item, "originalname", "") == "test_java"]
    with ThreadPoolExecutor(3) as pool:
        yield dict(zip(asked, pool.map(run, asked)))


@pytest.mark.parametrize("name", CHECKS)
def test_java(results, name):
    assert results[name].splitlines()[-1:] == ["ok"], results[name]
