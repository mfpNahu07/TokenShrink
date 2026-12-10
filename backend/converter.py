from __future__ import annotations

from dataclasses import dataclass
import os
import re
import tempfile
from pathlib import Path
from typing import Optional

from charset_normalizer import from_bytes as detect_encoding
from markitdown import MarkItDown
import pymupdf
import pymupdf4llm
import pymupdf4llm.helpers.pymupdf_rag as pymupdf_rag
import tiktoken

SUPPORTED_EXTENSIONS: set[str] = {
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
    ".html",
    ".htm",
    ".csv",
    ".txt",
    ".md",
    ".json",
    ".xml",
}

TEXT_EXTENSIONS: set[str] = {".txt", ".md"}

MAX_FILE_SIZE_BYTES: int = 50 * 1024 * 1024  # 50 MB

_markitdown = MarkItDown()
_tiktoken_encoder = None
_tiktoken_failed = False

# Precompiled regexes for post-processing
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_HEADING_WRAP_BOLD_RE = re.compile(r"^\*\*(.+)\*\*$")
_HEADING_WRAP_ITALIC_RE = re.compile(r"^[_*](.+)[_*]$")
_PICTURE_OMITTED_RE = re.compile(
    r"^\s*(?:\*\*)?==> picture \[.*?\] intentionally omitted <==(?:\*\*)?\s*$"
)
_PICTURE_TEXT_MARKER_RE = re.compile(
    r"^\s*-{3,}\s*(?:start|end) of picture text\s*-{3,}\s*$", re.IGNORECASE
)
_UNICODE_BULLET_RE = re.compile(r"^(\s*)[•▪◦‣●■]\s+")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
_HYPHEN_BREAK_RE = re.compile(r"([A-Za-zÀ-ÖØ-öø-ÿ]{2,})-\n([a-zà-öø-ÿ]{2,})")
_SPACED_PUNCT_AFTER_EMPH_RE = re.compile(r"(\*\*[^*\n]+\*\*|_[^_\n]+_)\s+([.,;:!?])")
_EMPTY_EMPHASIS_RE = re.compile(r"(\*\*\s*\*\*|__\s*__|(?<!\w)_\s+_(?!\w))")
_HTML_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_INLINE_BOLD_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_INLINE_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)|(?<!\w)_([^_\n]+)_(?!\w)")


@dataclass
class ConversionStats:
    tokens: int
    raw_tokens: int
    tokens_saved: int
    reduction_pct: float
    characters: int
    words: int
    pages: Optional[int]
    engine: str

    def to_dict(self) -> dict:
        return {
            "tokens": self.tokens,
            "raw_tokens": self.raw_tokens,
            "tokens_saved": self.tokens_saved,
            "reduction_pct": self.reduction_pct,
            "characters": self.characters,
            "words": self.words,
            "pages": self.pages,
            "engine": self.engine,
        }


@dataclass
class ConversionResult:
    markdown: str
    filename: str
    stats: ConversionStats
    warning: Optional[str] = None


class ConversionError(Exception):
    """Raised when a document cannot be converted due to invalid or encrypted input."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def count_tokens(text: str) -> int:
    """Count tokens using tiktoken o200k_base, with a safe heuristic fallback."""
    global _tiktoken_encoder, _tiktoken_failed
    if not text:
        return 0
    if _tiktoken_encoder is None and not _tiktoken_failed:
        try:
            _tiktoken_encoder = tiktoken.get_encoding("o200k_base")
        except Exception:
            _tiktoken_failed = True
    if _tiktoken_encoder is not None:
        return len(_tiktoken_encoder.encode(text, disallowed_special=()))
    return max(1, round(len(text) / 4))


def _is_table_separator(cells: list[str]) -> bool:
    if not cells:
        return False
    return all(
        bool(c.strip()) and all(ch in "-:–— " for ch in c.strip()) and "-" in c
        for c in cells
    )


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return stripped.split("|")


_INLINE_CODE_SPLIT_RE = re.compile(r"(`[^`\n]+`)")


def _strip_inline_emphasis_preserving_code(text: str) -> str:
    parts = _INLINE_CODE_SPLIT_RE.split(text)
    for idx in range(0, len(parts), 2):
        segment = parts[idx]
        segment = _INLINE_BOLD_RE.sub(lambda m: m.group(1) or m.group(2), segment)
        segment = _INLINE_ITALIC_RE.sub(lambda m: m.group(1) or m.group(2), segment)
        parts[idx] = segment
    return "".join(parts)


def _format_table_row(cells: list[str], *, compact: bool) -> str:
    cleaned_cells = []
    for cell in cells:
        c = _HTML_BR_RE.sub(" ", cell)
        c = re.sub(r"\s+", " ", c).strip()
        if compact:
            c = _strip_inline_emphasis_preserving_code(c)
        cleaned_cells.append(c)
    if compact:
        return "|" + "|".join(cleaned_cells) + "|"
    return "| " + " | ".join(cleaned_cells) + " |"


def _format_separator_row(col_count: int, *, compact: bool) -> str:
    if compact:
        return "|" + "|".join("---" for _ in range(col_count)) + "|"
    return "| " + " | ".join("---" for _ in range(col_count)) + " |"


def _strip_heading_emphasis(heading_text: str) -> str:
    text = heading_text.strip()
    while True:
        m = _HEADING_WRAP_BOLD_RE.match(text)
        if m:
            text = m.group(1).strip()
            continue
        m = _HEADING_WRAP_ITALIC_RE.match(text)
        if m:
            text = m.group(1).strip()
            continue
        break
    return text


def clean_markdown(text: str, *, compact: bool = False) -> str:
    """
    Post-process extracted Markdown into clean, token-efficient Markdown
    while preserving headings, tables, lists, and code blocks.
    """
    if not text:
        return ""

    # Normalize line endings and invisible Unicode artifacts
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    text = text.replace("\u200b", "").replace("\ufeff", "").replace("\u00ad", "")
    text = text.replace("\f", "\n\n")

    lines = text.split("\n")
    processed: list[str] = []

    in_code_block = False
    in_table = False
    seen_table_separator = False
    table_col_count = 0

    for raw_line in lines:
        stripped = raw_line.strip()

        # Preserve fenced code blocks verbatim
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code_block = not in_code_block
            in_table = False
            seen_table_separator = False
            processed.append(raw_line.rstrip())
            continue

        if in_code_block:
            processed.append(raw_line.rstrip())
            continue

        # Skip PDF picture-omission boilerplate
        if _PICTURE_OMITTED_RE.match(stripped) or _PICTURE_TEXT_MARKER_RE.match(stripped):
            continue

        # Blank line resets table context
        if not stripped:
            in_table = False
            seen_table_separator = False
            table_col_count = 0
            processed.append("")
            continue

        # Markdown table handling (only for real pipe-delimited rows)
        is_table_row = stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2
        if is_table_row:
            cells = _split_table_row(stripped)
            if not in_table:
                in_table = True
                seen_table_separator = False
                table_col_count = len(cells)

            if _is_table_separator(cells):
                if not seen_table_separator:
                    seen_table_separator = True
                    processed.append(_format_separator_row(max(table_col_count, len(cells)), compact=compact))
                continue

            # Discard rows where every cell is empty
            if not any(c.strip() for c in cells):
                continue

            processed.append(_format_table_row(cells, compact=compact))
            continue

        in_table = False
        seen_table_separator = False
        table_col_count = 0

        # Optionally drop horizontal rules in compact mode
        if compact and _HR_RE.match(stripped):
            continue

        # Normalize headings: strip redundant bold/italic wrappers (# **Title** -> # Title)
        heading_match = _HEADING_RE.match(stripped)
        if heading_match:
            hashes, title = heading_match.groups()
            clean_title = _strip_heading_emphasis(title)
            if clean_title:
                processed.append(f"{hashes} {clean_title}")
            continue

        # Normalize Unicode bullets to standard Markdown dash
        line = _UNICODE_BULLET_RE.sub(r"\1- ", raw_line.rstrip())

        # Remove empty emphasis artifacts and fix spaced punctuation after emphasis
        line = _EMPTY_EMPHASIS_RE.sub("", line)
        line = _SPACED_PUNCT_AFTER_EMPH_RE.sub(r"\1\2", line)

        # Collapse runs of internal spaces (preserving leading indentation for nested lists)
        leading_spaces = len(line) - len(line.lstrip(" "))
        body = re.sub(r"[ \t]{2,}", " ", line.lstrip(" ")).rstrip()

        if compact:
            body = _strip_inline_emphasis_preserving_code(body)

        indent = " " * (leading_spaces if _LIST_ITEM_RE.match(line) else 0)
        processed.append(f"{indent}{body}")

    # Tighten blank lines between consecutive list items and collapse multiple blank lines
    tightened: list[str] = []
    in_code_block = False
    n = len(processed)
    for idx, line in enumerate(processed):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code_block = not in_code_block
            tightened.append(line)
            continue
        if in_code_block:
            tightened.append(line)
            continue

        if line == "":
            prev_line = tightened[-1] if tightened else ""
            next_line = processed[idx + 1] if idx + 1 < n else ""
            # Remove blank line between consecutive list items
            if _LIST_ITEM_RE.match(prev_line) and _LIST_ITEM_RE.match(next_line):
                continue
            # Max 1 consecutive blank line
            if prev_line == "":
                continue
            tightened.append("")
        else:
            tightened.append(line)

    # Rejoin hyphenated word breaks outside code blocks
    final_chunks: list[str] = []
    in_code_block = False
    buffer: list[str] = []

    def _flush_buffer() -> None:
        if buffer:
            joined = "\n".join(buffer)
            joined = _HYPHEN_BREAK_RE.sub(r"\1\2", joined)
            final_chunks.append(joined)
            buffer.clear()

    for line in tightened:
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            _flush_buffer()
            in_code_block = not in_code_block
            final_chunks.append(line)
        elif in_code_block:
            final_chunks.append(line)
        else:
            buffer.append(line)
    _flush_buffer()

    return "\n".join(final_chunks).strip()


def _convert_pdf(
    content: bytes,
    *,
    include_headers_footers: bool,
) -> tuple[str, str, int, str, Optional[str]]:
    """
    Convert PDF bytes to raw Markdown using pymupdf4llm.
    Returns (raw_markdown, raw_baseline_text, page_count, engine_name, warning).
    """
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise ConversionError(f"Could not read PDF file: {exc}", status_code=400) from exc

    with doc:
        if doc.is_encrypted:
            raise ConversionError(
                "This PDF is password-protected and cannot be converted.",
                status_code=400,
            )

        page_count = doc.page_count
        raw_page_text = "\n\n".join(page.get_text("text") for page in doc)
        engine = "pymupdf4llm"

        try:
            raw_md = pymupdf4llm.to_markdown(
                doc,
                use_ocr=False,
                header=include_headers_footers,
                footer=include_headers_footers,
                show_progress=False,
            )
        except Exception:
            engine = "pymupdf-rag"
            raw_md = pymupdf_rag.to_markdown(
                doc,
                table_strategy="lines",
                show_progress=False,
            )

        # If layout mode produced nothing but plain text exists, fall back to heuristic mode
        if not raw_md.strip() and raw_page_text.strip():
            engine = "pymupdf-rag"
            raw_md = pymupdf_rag.to_markdown(
                doc,
                table_strategy="lines",
                show_progress=False,
            )

    warning = None
    if page_count > 0 and not raw_md.strip() and not raw_page_text.strip():
        warning = (
            "No selectable text was found in this PDF. It appears to be a scanned "
            "or image-only document, which requires OCR."
        )

    baseline = raw_page_text if count_tokens(raw_page_text) >= count_tokens(raw_md) else raw_md
    return raw_md, baseline, page_count, engine, warning


def _convert_text(content: bytes) -> tuple[str, str]:
    """Decode plain text/Markdown files handling UTF-8, UTF-16, and Windows/Latin encodings."""
    for encoding in ("utf-8-sig",):
        try:
            return content.decode(encoding), "text"
        except UnicodeDecodeError:
            pass

    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return content.decode("utf-16"), "text"
        except UnicodeDecodeError:
            pass

    matches = detect_encoding(content)
    best = matches.best()
    if best is not None:
        # On short Western-European files, prefer cp1252 when it is an equally valid match
        if best.encoding not in {"cp1252", "latin_1", "iso8859_1"}:
            for candidate in matches:
                if candidate.encoding == "cp1252" and candidate.chaos <= best.chaos + 0.05:
                    return str(candidate), "text"
        return str(best), "text"

    return content.decode("cp1252", errors="replace"), "text"


def _convert_with_markitdown(content: bytes, suffix: str) -> tuple[str, str]:
    """Convert Office, HTML, CSV, JSON, and XML files safely via a unique temp file."""
    temp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            temp_path = tmp.name

        result = _markitdown.convert(temp_path)
        return result.text_content or "", "markitdown"
    except Exception as exc:
        raise ConversionError(f"Failed to convert {suffix} file: {exc}", status_code=422) from exc
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def convert_document(
    content: bytes,
    filename: str,
    *,
    include_headers_footers: bool = False,
    compact: bool = False,
) -> ConversionResult:
    """Validate, extract, post-process, and measure token stats for an uploaded document."""
    safe_name = Path(filename or "document").name
    ext = Path(safe_name).suffix.lower()

    if ext not in SUPPORTED_EXTENSIONS:
        supported_list = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ConversionError(
            f"Unsupported file type '{ext or 'unknown'}'. Supported formats: {supported_list}",
            status_code=400,
        )

    if len(content) == 0:
        raise ConversionError("Uploaded file is empty.", status_code=400)

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise ConversionError(
            f"File exceeds the maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
            status_code=413,
        )

    pages: Optional[int] = None
    warning: Optional[str] = None

    if ext == ".pdf":
        raw_md, baseline_text, pages, engine, warning = _convert_pdf(
            content,
            include_headers_footers=include_headers_footers,
        )
    elif ext in TEXT_EXTENSIONS:
        raw_md, engine = _convert_text(content)
        baseline_text = raw_md
    else:
        raw_md, engine = _convert_with_markitdown(content, ext)
        baseline_text = raw_md

    cleaned = clean_markdown(raw_md, compact=compact)

    final_tokens = count_tokens(cleaned)
    raw_tokens = max(count_tokens(baseline_text), count_tokens(raw_md), final_tokens)
    tokens_saved = max(0, raw_tokens - final_tokens)
    reduction_pct = round((tokens_saved / raw_tokens) * 100, 1) if raw_tokens > 0 else 0.0

    output_name = f"{Path(safe_name).stem}.md"
    stats = ConversionStats(
        tokens=final_tokens,
        raw_tokens=raw_tokens,
        tokens_saved=tokens_saved,
        reduction_pct=reduction_pct,
        characters=len(cleaned),
        words=len(cleaned.split()) if cleaned else 0,
        pages=pages,
        engine=engine,
    )

    return ConversionResult(
        markdown=cleaned,
        filename=output_name,
        stats=stats,
        warning=warning,
    )
