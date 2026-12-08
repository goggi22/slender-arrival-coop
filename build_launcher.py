"""Build the Windows launcher and a portable ZIP; run in a dedicated build venv."""

import hashlib
from pathlib import Path
import sys
import zipfile


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("Build the Windows executable on Windows.")
    try:
        import PyInstaller.__main__
    except ImportError:
        raise SystemExit("Install requirements-build.txt in a build venv first.") from None
    project = Path(__file__).resolve().parent
    output = project / "dist"
    work = project / "build/launcher"
    work.mkdir(parents=True, exist_ok=True)
    PyInstaller.__main__.run([
        str(project / "launcher.py"), "--name", "Slender-Coop-Launcher",
        "--onefile", "--windowed", "--noupx", "--noconfirm",
        "--distpath", str(output), "--workpath", str(work / "work"),
        "--specpath", str(work),
        "--add-data", f"{project / 'Mods'}:Mods",
        "--add-data", f"{project / 'local_demo.lua'}:.",
    ])
    executable = output / "Slender-Coop-Launcher.exe"
    archive = output / "Slender-Arrival-Coop-Launcher.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(executable, executable.name)
        for filename in ("Launch-Coop.bat", "README.md", "TODO.md", "docs/into-the-abyss.md"):
            bundle.write(project / filename, filename)
    checksums = "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in (executable, archive)
    )
    (output / "SHA256SUMS.txt").write_text(checksums, encoding="ascii")
    print(f"Built: {executable}\nPortable archive: {archive}")


if __name__ == "__main__":
    main()
