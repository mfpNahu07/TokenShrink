# TokenShrink (Document to Markdown Converter)

TokenShrink is a privacy-first, local web application designed to convert PDFs and other documents into clean, structured, token-efficient Markdown for AI models.

When feeding large documents to LLMs (ChatGPT, Claude, Gemini, or local models), raw PDFs waste context window limits and degrade parsing accuracy. TokenShrink extracts headings, tables, and lists while stripping layout noise, repeated page headers/footers, and redundant formatting.

![TokenShrink Preview](assets/preview.png)

## Key Features
- **Layout-Aware PDF Extraction:** Powered by `pymupdf4llm` to preserve headings, Markdown tables, lists, and reading order accurately.
- **Multi-Format Support:** Converts `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.html`, `.htm`, `.csv`, `.txt`, `.md`, `.json`, and `.xml`.
- **Real Token Metrics:** Measures exact token counts (`tiktoken` `o200k_base`) and tokens saved, with an optional **Compact mode** for maximum reduction.
- **100% Local & Private:** No cloud uploads. Everything runs locally via FastAPI.
- **Editable Output + Preview:** Edit Markdown directly, switch to rendered Preview, copy to clipboard, or download `.md`.

## Prerequisites
- Python 3.10+ installed on your machine.

## Installation

1. **Clone or Download** this repository.
2. **Create and Activate a Virtual Environment** in the project root:
   ```bash
   # Windows (PowerShell)
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1

   # macOS/Linux
   python3 -m venv .venv
   source .venv/bin/activate
   ```
3. **Install Dependencies**:
   ```bash
   pip install -r backend/requirements.txt
   ```

## Running the App

1. Make sure your `.venv` virtual environment is activated.
2. Start the FastAPI server from the project root:
   ```bash
   uvicorn backend.main:app --port 8000
   ```
   *(Or from inside `backend/`: `uvicorn main:app --port 8000`)*
3. Open **http://127.0.0.1:8000** in your browser (or open `frontend/index.html` directly).
4. Drag and drop your file to convert!

## Running Tests

```bash
pip install pytest httpx
pytest
```

## License
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
