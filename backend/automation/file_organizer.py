"""
VYOM Safe File Organizer – dry-run preview + user-confirmed non-overwriting file organization.
Restricted to user-owned folders; strictly refuses Windows system and runtime directories.
"""
import os
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple


CATEGORY_EXTENSIONS: Dict[str, set] = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".csv", ".xlsx", ".xls", ".pptx", ".odt"},
    "Images": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico", ".tiff"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
    "Video": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Code": {".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".html", ".css", ".xml", ".yaml", ".yml", ".sql"},
    "Installers": {".exe", ".msi", ".msix"},
}

KNOWN_USER_ALIASES = {
    "downloads": lambda: Path.home() / "Downloads",
    "download": lambda: Path.home() / "Downloads",
    "desktop": lambda: Path.home() / "Desktop",
    "documents": lambda: Path.home() / "Documents",
    "document": lambda: Path.home() / "Documents",
    "pictures": lambda: Path.home() / "Pictures",
    "music": lambda: Path.home() / "Music",
    "videos": lambda: Path.home() / "Videos",
}

FORBIDDEN_PARTS = {"windows", "program files", "program files (x86)", "programdata", "system32", "syswow64", "$recycle.bin"}


class FileOrganizer:
    """Safe, preview-first folder organizer for top-level user files."""

    @staticmethod
    def resolve_safe_folder(folder_spec: str) -> Tuple[bool, Optional[Path], str]:
        raw = (folder_spec or "").strip().strip('"').strip("'")
        if not raw:
            return False, None, "Specify a folder such as Downloads, Desktop, Documents, or pick a folder."

        low = raw.lower()
        if low in KNOWN_USER_ALIASES:
            target = KNOWN_USER_ALIASES[low]()
        else:
            target = Path(os.path.expandvars(raw)).expanduser()

        try:
            resolved = target.resolve()
        except Exception as e:
            return False, None, f"Invalid folder path: {e}"

        if not resolved.exists() or not resolved.is_dir():
            return False, None, f"Folder not found: {resolved}"

        # Never touch drive roots or protected Windows OS directories
        if resolved == Path(resolved.anchor) or resolved == Path.home():
            return False, None, f"Refused for safety: cannot organize root/home directory ({resolved})."

        parts_lower = {p.lower() for p in resolved.parts}
        if parts_lower & FORBIDDEN_PARTS or any(p.startswith(".") for p in resolved.parts if len(p) > 1):
            return False, None, f"Refused for safety: protected system or hidden directory ({resolved})."

        # Never reorganize app source tree itself
        app_root = Path(__file__).resolve().parents[2]
        if resolved == app_root or app_root in resolved.parents or resolved in app_root.parents:
            return False, None, f"Refused for safety: cannot reorganize VYOM application directory ({resolved})."

        return True, resolved, ""

    @staticmethod
    def classify_extension(ext: str) -> str:
        low = (ext or "").lower()
        for cat, exts in CATEGORY_EXTENSIONS.items():
            if low in exts:
                return cat
        return "Other"

    @staticmethod
    def _non_overwriting_target(dest_dir: Path, filename: str) -> Path:
        candidate = dest_dir / filename
        if not candidate.exists():
            return candidate
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        idx = 1
        while candidate.exists():
            candidate = dest_dir / f"{stem} ({idx}){suffix}"
            idx += 1
        return candidate

    @classmethod
    def preview_plan(cls, folder_spec: str, max_items: int = 200) -> dict:
        ok, folder, err = cls.resolve_safe_folder(folder_spec)
        if not ok or folder is None:
            return {"ok": False, "error": err}

        moves: List[dict] = []
        counts: Dict[str, int] = {}
        try:
            entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
        except PermissionError as e:
            return {"ok": False, "error": f"Permission denied accessing {folder}: {e}"}

        for entry in entries:
            if len(moves) >= max_items:
                break
            try:
                if not entry.is_file() or entry.is_symlink():
                    continue
                if entry.name.startswith(".") or entry.name.lower() in {"desktop.ini", "thumbs.db"}:
                    continue
                cat = cls.classify_extension(entry.suffix)
                moves.append({
                    "name": entry.name,
                    "src": str(entry),
                    "category": cat,
                    "target_dir": str(folder / cat),
                })
                counts[cat] = counts.get(cat, 0) + 1
            except OSError:
                continue

        if not moves:
            return {"ok": True, "folder": str(folder), "moves": [], "counts": {}, "summary": f"No top-level files to organize in {folder}."}

        breakdown = ", ".join(f"{cat}: {n}" for cat, n in sorted(counts.items()))
        return {
            "ok": True,
            "folder": str(folder),
            "moves": moves,
            "counts": counts,
            "summary": f"Ready to organize {len(moves)} file(s) in {folder} ({breakdown}). Subfolders are untouched and duplicate filenames are renamed cleanly without overwriting.",
        }

    @classmethod
    def execute_plan(cls, folder_spec: str) -> dict:
        plan = cls.preview_plan(folder_spec)
        if not plan.get("ok"):
            return plan
        moves = plan.get("moves") or []
        if not moves:
            return plan

        moved = 0
        errors: List[str] = []
        for item in moves:
            src = Path(item["src"])
            dest_dir = Path(item["target_dir"])
            if not src.exists():
                continue
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                dst = cls._non_overwriting_target(dest_dir, src.name)
                shutil.move(str(src), str(dst))
                moved += 1
            except Exception as e:
                errors.append(f"{src.name}: {e}")

        return {
            "ok": moved > 0 or not errors,
            "folder": plan["folder"],
            "moved": moved,
            "errors": errors,
            "summary": f"Organized {moved} file(s) in {plan['folder']}." + (f" ({len(errors)} skipped)" if errors else ""),
        }
