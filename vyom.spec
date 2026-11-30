# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

vosk_datas, vosk_binaries, vosk_hidden = collect_all("vosk")
sd_datas, sd_binaries, sd_hidden = collect_all("_sounddevice_data")

datas = [
    ("frontend/dist", "frontend/dist"),
    ("assets/branding", "assets/branding"),
    (".env.example", "."),
] + vosk_datas + sd_datas

binaries = vosk_binaries + sd_binaries

hiddenimports = [
    "pyttsx3.drivers",
    "pyttsx3.drivers.sapi5",
    "comtypes",
    "comtypes.gen",
    "google.genai",
    "sounddevice",
    "speech_recognition",
    "PySide6.QtSvg",
    "PySide6.QtPdf",
    "PySide6.QtNetwork",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
] + vosk_hidden + sd_hidden

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "scipy",
        "pandas",
        "google.generativeai",
        "pytest",
        "IPython",
        "jupyter",
        "notebook",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VYOM",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="assets/branding/icon.ico",
    version="version_info.txt",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="VYOM",
)
