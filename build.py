"""Build Waymark without modifying installed applications or user data."""
import argparse
import hashlib
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build"
VERSION_FILE = ROOT / "VERSION"
SOURCES = ROOT / "macos" / "Sources"


def version(bump=None):
    value = VERSION_FILE.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", value):
        raise SystemExit("VERSION must be MAJOR.MINOR.PATCH")
    if bump:
        major, minor, patch = map(int, value.split("."))
        value = {"patch": f"{major}.{minor}.{patch + 1}",
                 "minor": f"{major}.{minor + 1}.0",
                 "major": f"{major + 1}.0.0"}[bump]
        VERSION_FILE.write_text(value + "\n", encoding="ascii")
    return value


def run(*args):
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def macos(release, work):
    if sys.platform != "darwin":
        raise SystemExit("Build the Mac app on macOS with Xcode Command Line Tools.")
    app = work / "Waymark.app"
    contents = app / "Contents"
    binary = contents / "MacOS" / "Waymark"
    binary.parent.mkdir(parents=True)
    resources = contents / "Resources"
    resources.mkdir()
    app_info = json.loads((ROOT / "APP_INFO.json").read_text(encoding="utf-8"))
    info = dict(WaymarkDeveloper=app_info["developerName"], WaymarkProjectURL=app_info["projectURL"], CFBundleName="Waymark", CFBundleExecutable="Waymark",
                CFBundleIdentifier="local.waymark.desktop", CFBundlePackageType="APPL",
                CFBundleShortVersionString=release, CFBundleVersion=release,
                CFBundleIconFile="AppIcon", LSUIElement=True, NSHighResolutionCapable=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    shutil.copyfile(ROOT / "macos" / "AppIcon.icns", resources / "AppIcon.icns")
    cache = OUT / ".swift-cache"
    run("xcrun", "swiftc", "-O", "-swift-version", "5", "-module-cache-path",
        cache, *sorted(SOURCES.glob("*.swift")), "-o", binary)
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--strict", app)
    archive = OUT / f"Waymark-{release}-macOS-{platform.machine()}.zip"
    run("ditto", "-c", "-k", "--keepParent", app, work / archive.name)
    (work / archive.name).replace(archive)
    print(archive)


def windows_kit(release):
    archive = OUT / f"Waymark-{release}-Windows-build-kit.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as kit:
        for name in ("build.py", "Build-Windows.bat", "VERSION", "APP_INFO.json", "README.md", "LICENSE", "windows/requirements.txt",
                     "windows/motion.py", "windows/waymark.py", "windows/workflows.py",
                     "windows/library.py", "windows/native.py", "windows/smoke.py",
                     "windows/installer.iss", "windows/scan.ps1", "windows/transfer.py", "windows/playback.py"):
            kit.write(ROOT / name, "Waymark/" + name)
    print(archive)


def verify_windows_metadata(installer, installed, release, developer):
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Waymark.Desktop_is1"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as entry:
        for field, expected in (("Publisher", developer), ("DisplayVersion", release)):
            actual = winreg.QueryValueEx(entry, field)[0]
            if actual != expected:
                raise SystemExit(f"Installed {field} is {actual!r}, expected {expected!r}")

    # Read the compiled resources Windows Explorer uses, including the installed copy.
    check = """
    $ErrorActionPreference = 'Stop'
    $info = (Get-Item -LiteralPath $env:WAYMARK_FILE).VersionInfo
    if ($info.CompanyName.Trim() -cne $env:WAYMARK_DEVELOPER -or
        $info.ProductName.Trim() -cne 'Waymark' -or
        $info.ProductVersion.Trim() -ne $env:WAYMARK_VERSION -or
        $info.FileVersion.Trim() -ne $env:WAYMARK_VERSION) {
        throw "Incorrect version or developer metadata in $env:WAYMARK_FILE ($info)"
    }
    """
    for path in (installer, installed / "Waymark.exe"):
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", check],
                       env={**os.environ, "WAYMARK_FILE": str(path), "WAYMARK_DEVELOPER": developer,
                            "WAYMARK_VERSION": release}, check=True, timeout=30)


def windows(release, work, stage=None):
    if sys.platform != "win32":
        if stage:
            raise SystemExit("Signing stages require Windows")
        windows_kit(release)
        print("Extract the kit on Windows and run Build-Windows.bat to compile the EXE.")
        return
    app_info = json.loads((ROOT / "APP_INFO.json").read_text(encoding="utf-8"))
    developer = app_info["developerName"].strip()
    if not developer:
        raise SystemExit("APP_INFO.json requires a developerName")
    payload = work / "Waymark"
    installer = work / f"Waymark-{release}-Windows-Setup.exe"
    scan = ["powershell.exe", "-NoProfile", "-File", ROOT / "windows" / "scan.ps1", "-ScanPath"]
    if stage in (None, "app"):
        build_windows_app(release, work, developer)
        if stage == "app":
            run(*scan, payload)
            return
    if stage in (None, "installer"):
        run(*scan, payload)
        compile_installer(release, work, developer, payload, app_info)
        if stage == "installer":
            run(*scan, installer)
            return
    run(*scan, installer)
    test_installer(release, work, developer, installer, stage == "verify")


def build_windows_app(release, work, developer):
    python = OUT / ".venv" / "Scripts" / "python.exe"
    if not python.exists():
        run(sys.executable, "-m", "venv", OUT / ".venv")
    run(python, "-m", "pip", "install", "-r", "windows/requirements.txt")
    run(python, "-c", "import tkinter, pynput.mouse")
    numbers = tuple(map(int, release.split("."))) + (0,)
    metadata = work / "version.txt"
    metadata.write_text(f"""VSVersionInfo(
      ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, OS=0x40004, fileType=1),
      kids=[StringFileInfo([StringTable('040904B0', [
        StringStruct('ProductName','Waymark'), StringStruct('CompanyName',{developer!r}),
        StringStruct('FileDescription','Waymark'), StringStruct('OriginalFilename','Waymark.exe'),
        StringStruct('InternalName','Waymark'), StringStruct('FileVersion','{release}'),
        StringStruct('LegalCopyright',{'Copyright (c) ' + developer!r}),
        StringStruct('Comments',{'Developed by ' + developer!r}),
        StringStruct('ProductVersion','{release}')])]),
        VarFileInfo([VarStruct('Translation',[1033,1200])])])""", encoding="utf-8")
    name = "Waymark"
    run(python, "-m", "PyInstaller", "--noconfirm", "--onedir", "--noupx", "--windowed",
        "--name", name, "--specpath", work, "--workpath", work / "cache",
        "--distpath", work, "--version-file", metadata, "--add-data", f"{VERSION_FILE};.",
        "--add-data", f"{ROOT / 'APP_INFO.json'};.", "--collect-submodules", "pynput", ROOT / "windows" / "waymark.py")
    shutil.copyfile(ROOT / "LICENSE", work / name / "LICENSE.txt")


def compile_installer(release, work, developer, payload, app_info):
    compiler = shutil.which("ISCC.exe") or Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe"
    if not Path(compiler).is_file():
        raise SystemExit("Install Inno Setup 6 from https://jrsoftware.org/isinfo.php and rebuild.")
    run(compiler, f"/DReleaseVersion={release}", f"/DDeveloperName={developer}",
        f"/DProjectURL={app_info['projectURL']}", f"/DPayloadDir={payload}",
        f"/DInstallerDir={work}", ROOT / "windows" / "installer.iss")


def test_installer(release, work, developer, installer, staged):
    installed = work / "test-install"
    subprocess.run([installer, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                    f"/DIR={installed}", f"/LOG={work / 'install.log'}"], check=True, timeout=90)
    test_data = work / "test-data"
    sentinel = test_data / "Waymark" / "profiles" / "preserve.txt"
    sentinel.parent.mkdir(parents=True, exist_ok=True)
    sentinel.write_text("preserve user profiles", encoding="utf-8")
    smoke_log = work / "smoke-test.log"
    try:
        verify_windows_metadata(installer, installed, release, developer)
        if staged and (installed / "Waymark.exe").read_bytes() != (work / "Waymark" / "Waymark.exe").read_bytes():
            raise SystemExit("Installed executable differs from the staged app")
        subprocess.run([installed / "Waymark.exe", "--smoke-test"], check=True, timeout=90,
                       env={**os.environ, "LOCALAPPDATA": str(test_data), "WAYMARK_SMOKE_LOG": str(smoke_log)})
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        if smoke_log.exists():
            print(smoke_log.read_text(encoding="utf-8"), flush=True)
        raise
    finally:
        subprocess.run([installed / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                   check=True, timeout=90)
    if (installed / "Waymark.exe").exists() or not sentinel.exists():
        raise SystemExit("Uninstall check failed: app removal or profile preservation failed.")
    destination = OUT / installer.name
    installer.replace(destination)
    checksum = hashlib.sha256(destination.read_bytes()).hexdigest()
    (OUT / f"{destination.stem}-SHA256.txt").write_text(f"{checksum}  {destination.name}\n", encoding="ascii")
    print(destination)


def check(work):
    for path in (ROOT / "windows").glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests")
    if sys.platform == "darwin":
        swift = ["xcrun", "swiftc", "-swift-version", "5", "-module-cache-path", OUT / ".swift-cache"]
        run(*swift, "-typecheck", *sorted(SOURCES.glob("*.swift")))
        for case, source in [("area", "Areas"), ("speed", "PlaybackSpeed")]:
            shutil.copyfile(ROOT / "tests" / f"{case}-tests.swift", work / "main.swift")
            run(*swift, SOURCES / f"{source}.swift", work / "main.swift", "-o", work / case)
            run(work / case)
        shutil.copyfile(ROOT / "tests" / "flow-tests.swift", work / "main.swift")
        run(*swift, SOURCES / "Models.swift", SOURCES / "Areas.swift", SOURCES / "FlowFiles.swift",
            work / "main.swift", "-o", work / "flows")
        run(work / "flows")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?", choices=["mac", "windows", "all", "check", "ui-test", "version"],
                        default="all" if sys.platform == "darwin" else "windows")
    parser.add_argument("--bump", choices=["patch", "minor", "major"])
    parser.add_argument("--stage", choices=["app", "installer", "verify"],
                        help="Windows CI only. Preserve intermediate files across signing requests.")
    args = parser.parse_args()
    if args.stage and args.target != "windows":
        parser.error("--stage requires the windows target")
    if args.bump and args.target != "version":
        parser.error("Use 'version --bump' separately. Builds never change VERSION.")
    release = version(args.bump)
    print(f"Waymark {release}", flush=True)
    if args.target == "version":
        return
    OUT.mkdir(exist_ok=True)
    if args.stage:
        staging = OUT / "signing"
        if args.stage == "app":
            staging.mkdir()
            (staging / "VERSION").write_bytes(VERSION_FILE.read_bytes())
        elif (staging / "VERSION").read_bytes() != VERSION_FILE.read_bytes():
            raise SystemExit("Signing stage version mismatch")
        windows(release, staging, args.stage)
        return
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        work = Path(tmp)
        if args.target == "ui-test":
            if sys.platform != "darwin":
                raise SystemExit("The AppKit tests require a Mac desktop.")
            shutil.copyfile(ROOT / "tests/card-tests.swift", work / "main.swift")
            run("xcrun", "swiftc", "-swift-version", "5", "-module-cache-path", OUT / ".swift-cache",
                *(p for p in sorted(SOURCES.glob("*.swift")) if p.name != "main.swift"),
                work / "main.swift", "-o", work / "card")
            run(work / "card")
        if args.target == "check":
            check(work)
        if args.target in ("mac", "all"):
            macos(release, work)
        if args.target in ("windows", "all"):
            windows(release, work)


if __name__ == "__main__":
    main()
