"""
VYOM Reproducible Windows Release Builder.
Packages frontend/dist + Python runtime into dist/VYOM/VYOM.exe + portable ZIP
(and compiles Inno Setup installer if ISCC is installed).
"""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    frontend_index = ROOT / "frontend" / "dist" / "index.html"
    icon_ico = ROOT / "assets" / "branding" / "icon.ico"
    if not frontend_index.exists():
        raise FileNotFoundError("frontend/dist/index.html missing. Run 'cd frontend && npm run build' first.")
    if not icon_ico.exists():
        raise FileNotFoundError("assets/branding/icon.ico missing.")

    print("[Build] Running PyInstaller with vyom.spec...")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "vyom.spec"],
        cwd=ROOT,
        check=True,
    )

    out_dir = ROOT / "dist" / "VYOM"
    exe_path = out_dir / "VYOM.exe"
    if not exe_path.exists():
        raise RuntimeError(f"Expected executable not found at {exe_path}")

    # Security audit: ensure no .env or personal vyom.db leaked into bundle
    for forbidden in out_dir.rglob("*.db"):
        raise RuntimeError(f"Security error: database file leaked into release bundle: {forbidden}")
    for forbidden in out_dir.rglob(".env"):
        raise RuntimeError(f"Security error: .env file leaked into release bundle: {forbidden}")

    # Create portable ZIP archive cleanly (fast deflate keeps 400+ MB Qt bundle snappy)
    zip_file = ROOT / "dist" / "VYOM-Windows-Portable-v1.0.0.zip"
    if zip_file.exists():
        zip_file.unlink()
    with zipfile.ZipFile(zip_file, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
        for file_path in out_dir.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, arcname=Path("VYOM") / file_path.relative_to(out_dir))
    print(f"[Build] Portable package ready: {zip_file} ({zip_file.stat().st_size // (1024*1024)} MB)")

    # Optional Inno Setup compilation if ISCC.exe is installed
    iscc = shutil.which("iscc") or shutil.which("ISCC")
    if iscc:
        print(f"[Build] Running Inno Setup: {iscc}")
        subprocess.run([iscc, str(ROOT / "installer" / "vyom_installer.iss")], cwd=ROOT, check=True)
    else:
        print("[Build] Inno Setup (iscc) not installed; generated portable ZIP + installer/vyom_installer.iss.")


if __name__ == "__main__":
    main()
