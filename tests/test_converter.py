from __future__ import annotations

import io
import pytest
import pymupdf
from fastapi.testclient import TestClient

from backend.converter import ConversionError, clean_markdown, convert_document, count_tokens
from backend.main import app


def _make_html_pdf(html: str) -> bytes:
    story = pymupdf.Story(html=html)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (50, 50, -50, -50)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()


def _make_image_only_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 120), 0)
    pix.set_rect(pix.irect, (80, 120, 200))
    page.insert_image(pymupdf.Rect(72, 72, 192, 192), pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


def test_clean_markdown_preserves_prose_and_spanish_words():
    raw = (
        "# **Plan de Estudios**\n\n"
        "Este documento describe la estructura general.\n\n"
        "Nivel\n"
        "I\n"
        "Carga horaria anual por cuatrimestre.\n"
    )
    cleaned = clean_markdown(raw)
    assert cleaned.startswith("# Plan de Estudios\n")
    assert "## **Este documento" not in cleaned
    assert "Nivel" in cleaned
    assert "\nI\n" in cleaned
    assert "Carga horaria anual por cuatrimestre." in cleaned


def test_clean_markdown_table_cleanup_and_compact():
    raw = (
        "|  Col A  |  **Col B**  |\n"
        "| --- | --- |\n"
        "| --- | --- |\n"
        "|   |   |\n"
        "|  101  |  Valor uno  |\n"
    )
    normal = clean_markdown(raw, compact=False)
    assert normal.count("| --- | --- |") == 1
    assert "| 101 | Valor uno |" in normal
    assert "|   |   |" not in normal

    compact = clean_markdown(raw, compact=True)
    assert "|Col A|Col B|" in compact
    assert "|101|Valor uno|" in compact
    assert count_tokens(compact) <= count_tokens(normal)


def test_clean_markdown_preserves_code_blocks_and_inline_code():
    raw = (
        "Use `_private_var_` and **bold** text.\n\n"
        "```python\n"
        "def foo(x):\n"
        "    # **keep_me**\n"
        "    return x_1 + _y_\n"
        "```\n"
    )
    compact = clean_markdown(raw, compact=True)
    assert "`_private_var_`" in compact
    assert "**bold**" not in compact
    assert "bold" in compact
    assert "# **keep_me**" in compact
    assert "return x_1 + _y_" in compact


def test_clean_markdown_bullets_hyphens_and_picture_markers():
    raw = (
        "• Primer elemento\n\n"
        "• Segundo elemento\n\n"
        "**==> picture [200 x 100] intentionally omitted <==**\n\n"
        "Este es un docu-\nmento largo con **75%** .\n"
    )
    cleaned = clean_markdown(raw)
    assert "- Primer elemento\n- Segundo elemento" in cleaned
    assert "intentionally omitted" not in cleaned
    assert "documento largo con **75%**." in cleaned


def test_convert_pdf_preserves_headings_tables_and_lists():
    pdf_bytes = _make_html_pdf(
        """
        <style>
          table { border-collapse: collapse; width: 100%; margin: 12px 0; }
          th, td { border: 1px solid #333; padding: 6px 8px; text-align: left; }
        </style>
        <h1>Arquitectura del Sistema</h1>
        <p>Resumen tecnico del modulo principal.</p>
        <h2>Componentes</h2>
        <table>
          <tr><th>Modulo</th><th>Funcion</th></tr>
          <tr><td>Backend</td><td>Extraccion y limpieza</td></tr>
          <tr><td>Frontend</td><td>Interfaz web local</td></tr>
        </table>
        <ul>
          <li>Procesamiento local</li>
          <li>Metricas reales de tokens</li>
        </ul>
        """
    )
    result = convert_document(pdf_bytes, "REPORT.PDF")
    assert result.filename == "REPORT.md"
    assert result.stats.pages == 1
    assert result.stats.tokens > 0
    assert result.warning is None
    assert "# Arquitectura del Sistema" in result.markdown
    assert "## Componentes" in result.markdown
    assert "| Backend | Extraccion y limpieza |" in result.markdown
    assert "- Procesamiento local" in result.markdown


def test_convert_scanned_pdf_returns_warning():
    pdf_bytes = _make_image_only_pdf()
    result = convert_document(pdf_bytes, "scanned.pdf")
    assert result.markdown == ""
    assert result.stats.pages == 1
    assert result.warning is not None
    assert "OCR" in result.warning


def test_convert_spanish_cp1252_txt_and_html():
    spanish_bytes = "Análisis matemático: año 2026, diseño rápido.\r\n".encode("cp1252")
    txt_res = convert_document(spanish_bytes, "../../notas.TXT")
    assert txt_res.filename == "notas.md"
    assert "Análisis matemático: año 2026, diseño rápido." in txt_res.markdown

    html_bytes = b"<h1>Title</h1><p>Hello <b>world</b></p>"
    html_res = convert_document(html_bytes, "page.html")
    assert html_res.filename == "page.md"
    assert "Title" in html_res.markdown
    assert "world" in html_res.markdown


def test_convert_rejects_empty_and_unsupported():
    with pytest.raises(ConversionError) as exc1:
        convert_document(b"", "empty.txt")
    assert exc1.value.status_code == 400

    with pytest.raises(ConversionError) as exc2:
        convert_document(b"binary", "malware.exe")
    assert exc2.value.status_code == 400


def test_api_endpoints():
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert ".pdf" in health.json()["supported_formats"]

    home = client.get("/")
    assert home.status_code == 200
    assert "TokenShrink" in home.text

    pdf_bytes = _make_html_pdf("<h1>API Test</h1><p>Works cleanly with <b>bold</b>.</p>")
    resp = client.post(
        "/convert",
        files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
        data={"compact": "true", "include_headers_footers": "false"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["filename"] == "sample.md"
    assert "# API Test" in payload["markdown"]
    assert "**bold**" not in payload["markdown"]
    assert payload["stats"]["tokens"] > 0

    bad = client.post(
        "/convert",
        files={"file": ("bad.exe", b"nope", "application/octet-stream")},
    )
    assert bad.status_code == 400

