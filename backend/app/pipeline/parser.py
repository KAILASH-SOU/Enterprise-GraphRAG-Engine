import csv
import hashlib
import io
import json
from pathlib import Path

from app.core.exceptions import ValidationError
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = frozenset({".txt", ".md", ".markdown", ".json", ".csv", ".pdf"})


def compute_content_hash(text: str) -> str:
    """Computes a normalized SHA-256 digest for content deduplication."""
    normalized = " ".join(text.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def extract_text_from_upload(filename: str, content: bytes) -> tuple[str, str]:
    """Parses uploaded bytes into plain text and detected source_type."""
    if not content:
        raise ValidationError("Uploaded file is empty.")

    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file extension '{ext or 'none'}'. "
            f"Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
        )

    if ext == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n\n".join(p.strip() for p in pages if p.strip())
        except Exception as exc:
            raise ValidationError("Failed to parse PDF document.") from exc
        if not text.strip():
            raise ValidationError("PDF document contains no extractable text.")
        return text, "pdf"

    try:
        decoded = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError("Text files must be valid UTF-8.") from exc

    if ext == ".json":
        try:
            parsed = json.loads(decoded)
            return json.dumps(parsed, indent=2), "json"
        except json.JSONDecodeError as exc:
            raise ValidationError("Invalid JSON file.") from exc

    if ext == ".csv":
        csv_reader = csv.reader(io.StringIO(decoded))
        lines = [" | ".join(row) for row in csv_reader if any(cell.strip() for cell in row)]
        text = "\n".join(lines)
        if not text.strip():
            raise ValidationError("CSV file contains no non-empty rows.")
        return text, "csv"

    source_type = "markdown" if ext in (".md", ".markdown") else "text"
    if not decoded.strip():
        raise ValidationError("Document contains only whitespace.")
    return decoded, source_type
