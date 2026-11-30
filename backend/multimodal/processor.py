"""
VYOM Multimodal Processor – safe local inspection & preparation for images and documents.
Supported:
  - Images: PNG, JPG, JPEG, WEBP, BMP, GIF (Pillow validation, proportional resize, thumbnail)
  - Documents: PDF (PySide6 QPdfDocument), DOCX (stdlib XML), TXT/MD/CSV/JSON/LOG/code
Never uploads or mutates files on inspection; outputs bounded facts + provenance metadata.
"""
import base64
import io
import os
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".html", ".css", ".xml", ".yaml", ".yml", ".ini", ".cfg"}
DOCUMENT_EXTENSIONS = {".pdf", ".docx"} | TEXT_EXTENSIONS

MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_DOC_BYTES = 20 * 1024 * 1024
MAX_DOC_CHARS = 36000
MAX_PDF_PAGES = 40
MAX_IMAGE_EDGE = 1568


class MultimodalProcessor:
    """Extracts document text safely and prepares compact image payloads."""

    @staticmethod
    def inspect_file(file_path: str) -> dict:
        """
        Inspect an image or document cleanly and return structured metadata + extracted/prepared content.
        Returns dict with {"ok": bool, "kind": "image"|"document", ...}.
        """
        raw_path = (file_path or "").strip().strip('"').strip("'")
        if not raw_path:
            return {"ok": False, "error": "No file path provided."}

        try:
            p = Path(raw_path).expanduser().resolve()
        except Exception as e:
            return {"ok": False, "error": f"Invalid file path: {e}"}

        if not p.exists() or not p.is_file():
            return {"ok": False, "error": f"File does not exist: {raw_path}"}

        ext = p.suffix.lower()
        size_bytes = p.stat().st_size

        if ext in IMAGE_EXTENSIONS:
            return MultimodalProcessor._process_image(p, ext, size_bytes)
        if ext in DOCUMENT_EXTENSIONS:
            return MultimodalProcessor._process_document(p, ext, size_bytes)

        return {
            "ok": False,
            "error": f"Unsupported file format '{ext or 'unknown'}'. Supported images: PNG, JPG, WEBP, BMP, GIF. Supported documents: PDF, DOCX, TXT, MD, CSV, JSON, LOG, code.",
        }

    @staticmethod
    def _process_image(path: Path, ext: str, size_bytes: int) -> dict:
        if size_bytes <= 0 or size_bytes > MAX_IMAGE_BYTES:
            return {"ok": False, "error": f"Image size must be between 1 B and {MAX_IMAGE_BYTES // (1024 * 1024)} MB."}
        try:
            from PIL import Image, ImageOps
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img)
                orig_w, orig_h = img.size
                # Keep memory bounded on i3-1215U / integrated graphics
                work = img.copy()
                if max(work.size) > MAX_IMAGE_EDGE:
                    work.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.Resampling.LANCZOS)

                out_buf = io.BytesIO()
                if work.mode in ("RGBA", "LA") or ext == ".png":
                    if work.mode not in ("RGB", "RGBA"):
                        work = work.convert("RGBA")
                    work.save(out_buf, format="PNG", optimize=True)
                    mime = "image/png"
                else:
                    if work.mode != "RGB":
                        work = work.convert("RGB")
                    work.save(out_buf, format="JPEG", quality=88, optimize=True)
                    mime = "image/jpeg"

                encoded_bytes = out_buf.getvalue()
                b64 = base64.b64encode(encoded_bytes).decode("ascii")

                # Small preview thumbnail for UI strip
                thumb = work.copy()
                thumb.thumbnail((160, 160), Image.Resampling.LANCZOS)
                thumb_buf = io.BytesIO()
                if thumb.mode != "RGB":
                    thumb = thumb.convert("RGB")
                thumb.save(thumb_buf, format="JPEG", quality=75)
                thumb_b64 = base64.b64encode(thumb_buf.getvalue()).decode("ascii")

                return {
                    "ok": True,
                    "kind": "image",
                    "name": path.name,
                    "path": str(path),
                    "ext": ext,
                    "mime_type": mime,
                    "size_bytes": size_bytes,
                    "width": orig_w,
                    "height": orig_h,
                    "summary": f"{orig_w}×{orig_h} image ({round(size_bytes / 1024, 1)} KB)",
                    "base64": b64,
                    "preview_data_url": f"data:image/jpeg;base64,{thumb_b64}",
                }
        except Exception as e:
            return {"ok": False, "error": f"Could not read image '{path.name}': {e}"}

    @staticmethod
    def _process_document(path: Path, ext: str, size_bytes: int) -> dict:
        if size_bytes <= 0 or size_bytes > MAX_DOC_BYTES:
            return {"ok": False, "error": f"Document size must be between 1 B and {MAX_DOC_BYTES // (1024 * 1024)} MB."}

        if ext == ".pdf":
            text, meta, warn = MultimodalProcessor._extract_pdf(path)
        elif ext == ".docx":
            text, meta, warn = MultimodalProcessor._extract_docx(path)
        else:
            text, meta, warn = MultimodalProcessor._extract_text_file(path)

        if warn and not text.strip():
            return {"ok": False, "error": warn}

        total_chars = len(text)
        truncated = total_chars > MAX_DOC_CHARS
        clipped = text[:MAX_DOC_CHARS] if truncated else text
        meta_str = meta + (f" (truncated to {MAX_DOC_CHARS:,} of {total_chars:,} chars)" if truncated else f" ({total_chars:,} chars)")
        return {
            "ok": True,
            "kind": "document",
            "name": path.name,
            "path": str(path),
            "ext": ext,
            "size_bytes": size_bytes,
            "summary": meta_str,
            "warning": warn or "",
            "extracted_text": clipped,
            "total_chars": total_chars,
            "truncated": truncated,
        }

    @staticmethod
    def _extract_pdf(path: Path) -> Tuple[str, str, Optional[str]]:
        try:
            from PySide6.QtPdf import QPdfDocument
            doc = QPdfDocument(None)
            err = doc.load(str(path))
            if err != QPdfDocument.Error.None_:
                return "", "PDF", f"Failed to open PDF '{path.name}' ({err})."
            total_pages = doc.pageCount()
            if total_pages <= 0:
                return "", "0 pages", f"PDF '{path.name}' has 0 pages."

            pages_read = min(total_pages, MAX_PDF_PAGES)
            parts: List[str] = []
            for idx in range(pages_read):
                page_txt = (doc.getAllText(idx).text() or "").strip()
                if page_txt:
                    parts.append(f"[Page {idx + 1}]\n{page_txt}")

            combined = "\n\n".join(parts).strip()
            meta = f"PDF • {pages_read}/{total_pages} page(s)" if total_pages > pages_read else f"PDF • {total_pages} page(s)"
            if not combined:
                return (
                    "",
                    meta,
                    f"PDF '{path.name}' ({total_pages} page(s)) contains no selectable text (likely scanned images). Attach page screenshots as images to analyze visually.",
                )
            return combined, meta, None
        except Exception as e:
            return "", "PDF", f"PDF extraction error: {e}"

    @staticmethod
    def _extract_docx(path: Path) -> Tuple[str, str, Optional[str]]:
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if "word/document.xml" not in zf.namelist():
                    return "", "DOCX", f"'{path.name}' is not a valid Word (.docx) document."
                info = zf.getinfo("word/document.xml")
                if info.file_size > 25 * 1024 * 1024:
                    return "", "DOCX", "DOCX XML content exceeds safe 25 MB extraction limit."
                xml_bytes = zf.read("word/document.xml")

            root = ET.fromstring(xml_bytes)
            paragraphs: List[str] = []
            for p_el in root.iter():
                if p_el.tag.endswith("}p"):
                    runs = [t_el.text for t_el in p_el.iter() if t_el.tag.endswith("}t") and t_el.text]
                    line = "".join(runs).strip()
                    if line:
                        paragraphs.append(line)

            combined = "\n".join(paragraphs).strip()
            meta = f"DOCX • {len(paragraphs)} paragraph(s)"
            if not combined:
                return "", meta, f"No readable text paragraphs found inside '{path.name}'."
            return combined, meta, None
        except zipfile.BadZipFile:
            return "", "DOCX", f"'{path.name}' is corrupted or not a valid ZIP-based DOCX file."
        except Exception as e:
            return "", "DOCX", f"DOCX extraction error: {e}"

    @staticmethod
    def _extract_text_file(path: Path) -> Tuple[str, str, Optional[str]]:
        raw = path.read_bytes()
        for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                lines = text.count("\n") + 1
                return text, f"{path.suffix.upper().lstrip('.')} • {lines} line(s)", None
            except UnicodeDecodeError:
                continue
        return "", path.suffix.upper(), f"Unable to decode text file '{path.name}'."

    @staticmethod
    def prepare_for_prompt(attachments: List[dict], user_text: str) -> Tuple[str, List[dict], List[str]]:
        """
        Convert validated frontend/bridge attachment specs into:
          (augmented_prompt_text, image_payloads, errors)
        Always loads from trusted local paths directly in Python so spoofed payloads cannot bypass checks.
        """
        image_payloads: List[dict] = []
        doc_sections: List[str] = []
        errors: List[str] = []

        for att in (attachments or [])[:4]:
            path = att.get("path") if isinstance(att, dict) else None
            if not path:
                continue
            res = MultimodalProcessor.inspect_file(path)
            if not res.get("ok"):
                errors.append(res.get("error", f"Failed to load {path}"))
                continue
            if res["kind"] == "image":
                image_payloads.append(res)
            elif res["kind"] == "document":
                doc_sections.append(
                    f"=== ATTACHED DOCUMENT: {res['name']} ({res['summary']}) ===\n"
                    f"{res['extracted_text']}\n"
                    f"=== END DOCUMENT: {res['name']} ==="
                )

        if not doc_sections and not image_payloads:
            return user_text, [], errors

        blocks: List[str] = []
        if doc_sections:
            blocks.append(
                "Ground your answer strictly in the attached document excerpt(s) below. "
                "Quote or cite exact source section/page numbers where present, and explicitly separate "
                "facts found in the document from any inference or assumption.\n\n"
                + "\n\n".join(doc_sections)
            )
        if image_payloads:
            img_list = ", ".join(f"{im['name']} ({im['summary']})" for im in image_payloads)
            blocks.append(f"Attached image(s): {img_list}.")

        prompt = "\n\n".join(blocks) + f"\n\nUser request:\n{user_text.strip() or 'Please analyze the attached file(s).'}"
        return prompt, image_payloads, errors


multimodal_processor = MultimodalProcessor()
