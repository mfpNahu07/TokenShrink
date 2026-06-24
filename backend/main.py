from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from markitdown import MarkItDown
import os
import re
import shutil

app = FastAPI()

# Allow CORS for the frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

markitdown = MarkItDown()


def clean_markdown(text: str) -> str:
    """
    Post-process raw markitdown output to produce cleaner, better-structured Markdown.
    Handles common issues with PDF extraction: broken tables, floating labels,
    plain-text titles, and orphan words.
    """
    lines = text.splitlines()
    result = []

    i = 0

    # --- Pass 1: Promote ALL leading non-table lines to headings ---
    # Everything before the first pipe character is a title/subtitle.
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line:
            continue
        if '|' in line:
            # Reached the table — put this line back and stop heading promotion
            i -= 1
            break
        result.append(f"## **{line}**")
        result.append("")

    # --- Pass 2: Process table and remaining content ---
    ROMAN_RE = re.compile(r'^(I{1,3}|IV|V?I{0,3}|IX|X{0,3})\s*$')
    ORPHAN_WORDS = {'carga', 'anual', 'horaria', 'nivel', 'cuatrimestre'}

    # Track whether we have already kept a separator for the current table block.
    # Reset whenever we exit a table (blank line encountered).
    seen_header_separator = False
    in_table = False

    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        i += 1

        # --- Blank line: exit table context ---
        if not line:
            if in_table:
                seen_header_separator = False
                in_table = False
            result.append("")
            continue

        is_table_row = line.startswith('|') and line.endswith('|')

        if is_table_row:
            in_table = True
            # Content inside pipes (removing all pipe characters)
            inner = line.replace('|', '').strip()

            # --- Detect separator rows: content is only dashes and spaces ---
            is_separator = bool(inner) and all(c in '-– ' for c in inner)

            if is_separator:
                if not seen_header_separator:
                    # First separator for this table = the proper header divider. Keep it.
                    seen_header_separator = True
                    result.append(line)
                # Any subsequent separator is a PDF artefact. Discard it.
                continue

            # --- Discard fully empty rows (only whitespace inside pipes) ---
            if not inner:
                continue

            result.append(line)

        else:
            # Non-table line
            in_table = False
            seen_header_separator = False

            # Skip orphan Roman numerals (I, II, III, IV outside a table)
            if ROMAN_RE.match(line):
                continue
            # Skip orphan column-header fragments
            if line.lower() in ORPHAN_WORDS:
                continue

            result.append(line)

    # --- Pass 3: Collapse triple+ consecutive blank lines to max 2 ---
    final = []
    blank_count = 0
    for line in result:
        if line == "":
            blank_count += 1
            if blank_count <= 2:
                final.append(line)
        else:
            blank_count = 0
            final.append(line)

    return "\n".join(final).strip()


@app.post("/convert")
async def convert_file(file: UploadFile = File(...)):
    if not file.filename.endswith(('.pdf', '.txt')):
         raise HTTPException(status_code=400, detail="Only PDF and TXT files are supported.")
    
    # Save the file temporarily
    temp_file_path = f"temp_{file.filename}"
    try:
        with open(temp_file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Convert using MarkItDown
        result = markitdown.convert(temp_file_path)
        raw_markdown = result.text_content

        # Post-process for cleaner output
        markdown_text = clean_markdown(raw_markdown)
        
        return JSONResponse(content={"markdown": markdown_text})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        # Cleanup temporary file
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)

@app.get("/")
def root():
    return {"message": "TokenShrink API is running."}
