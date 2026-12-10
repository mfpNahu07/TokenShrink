document.addEventListener('DOMContentLoaded', () => {
    const SUPPORTED_EXTENSIONS = [
        '.pdf', '.docx', '.pptx', '.xlsx',
        '.html', '.htm', '.csv', '.txt',
        '.md', '.json', '.xml'
    ];

    const API_URL = resolveApiUrl();

    const dropzone = document.getElementById('dropzone');
    const fileInput = document.getElementById('fileInput');
    const selectBtn = document.getElementById('selectBtn');
    const dropzoneContent = document.getElementById('dropzoneContent');
    const loadingState = document.getElementById('loadingState');
    const loadingText = document.getElementById('loadingText');
    const resultArea = document.getElementById('resultArea');
    const resultFileName = document.getElementById('resultFileName');
    const markdownOutput = document.getElementById('markdownOutput');
    const markdownPreview = document.getElementById('markdownPreview');
    const copyBtn = document.getElementById('copyBtn');
    const downloadBtn = document.getElementById('downloadBtn');
    const resetBtn = document.getElementById('resetBtn');
    const themeToggle = document.getElementById('themeToggle');
    const compactMode = document.getElementById('compactMode');
    const keepHeadersFooters = document.getElementById('keepHeadersFooters');
    const alertBanner = document.getElementById('alertBanner');
    const apiStatus = document.getElementById('apiStatus');
    const tabRaw = document.getElementById('tabRaw');
    const tabPreview = document.getElementById('tabPreview');

    const statTokens = document.getElementById('statTokens');
    const statSaved = document.getElementById('statSaved');
    const statWords = document.getElementById('statWords');
    const statChars = document.getElementById('statChars');
    const statPages = document.getElementById('statPages');
    const statPagesItem = document.getElementById('statPagesItem');

    let currentFileName = '';
    let lastUploadedFile = null;

    function resolveApiUrl() {
        if (window.ENV && window.ENV.API_URL) {
            return window.ENV.API_URL.replace(/\/+$/, '');
        }
        if (window.location.protocol === 'http:' || window.location.protocol === 'https:') {
            return window.location.origin;
        }
        return 'http://127.0.0.1:8000';
    }

    // Check backend connectivity on load
    async function checkBackendHealth() {
        try {
            const response = await fetch(`${API_URL}/health`, { method: 'GET' });
            if (!response.ok) throw new Error('Unhealthy');
            apiStatus.className = 'status-pill online';
            apiStatus.querySelector('.status-text').textContent = 'API Online';
        } catch {
            apiStatus.className = 'status-pill offline';
            apiStatus.querySelector('.status-text').textContent = 'API Offline';
            showAlert(
                `Cannot reach local backend at ${API_URL}. Start it with: uvicorn main:app --port 8000`,
                'warning'
            );
        }
    }
    checkBackendHealth();

    // Theme handling
    const savedTheme = localStorage.getItem('theme');
    if (savedTheme) {
        document.documentElement.setAttribute('data-theme', savedTheme);
    } else if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
        document.documentElement.setAttribute('data-theme', 'light');
    }

    themeToggle.addEventListener('click', () => {
        const currentTheme = document.documentElement.getAttribute('data-theme');
        if (currentTheme === 'light') {
            document.documentElement.removeAttribute('data-theme');
            localStorage.setItem('theme', 'dark');
        } else {
            document.documentElement.setAttribute('data-theme', 'light');
            localStorage.setItem('theme', 'light');
        }
    });

    // Alert helpers
    function showAlert(message, type = 'error') {
        alertBanner.textContent = message;
        alertBanner.className = `alert-banner ${type}`;
    }

    function clearAlert() {
        alertBanner.textContent = '';
        alertBanner.className = 'alert-banner hidden';
    }

    // Handle click on dropzone and button without double-triggering
    selectBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        fileInput.click();
    });

    dropzone.addEventListener('click', () => {
        if (!loadingState.classList.contains('hidden')) return;
        fileInput.click();
    });

    // Handle drag and drop
    dropzone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropzone.classList.add('dragover');
    });

    dropzone.addEventListener('dragleave', () => {
        dropzone.classList.remove('dragover');
    });

    dropzone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropzone.classList.remove('dragover');
        if (e.dataTransfer.files.length) {
            handleFile(e.dataTransfer.files[0]);
        }
    });

    // Handle file selection
    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length) {
            handleFile(e.target.files[0]);
        }
    });

    // Re-convert immediately if user toggles options after a conversion
    function reConvertIfLoaded() {
        if (lastUploadedFile && !resultArea.classList.contains('hidden')) {
            uploadFile(lastUploadedFile);
        }
    }
    compactMode.addEventListener('change', reConvertIfLoaded);
    keepHeadersFooters.addEventListener('change', reConvertIfLoaded);

    function handleFile(file) {
        clearAlert();
        const lowerName = file.name.toLowerCase();
        const isSupported = SUPPORTED_EXTENSIONS.some((ext) => lowerName.endsWith(ext));

        if (!isSupported) {
            showAlert(`Unsupported file format. Supported: ${SUPPORTED_EXTENSIONS.join(', ')}`, 'error');
            fileInput.value = '';
            return;
        }

        lastUploadedFile = file;
        uploadFile(file);
    }

    async function uploadFile(file) {
        clearAlert();
        resultArea.classList.add('hidden');
        dropzone.classList.remove('hidden');
        dropzoneContent.classList.add('hidden');
        loadingState.classList.remove('hidden');
        loadingText.textContent = `Converting "${file.name}"...`;

        const formData = new FormData();
        formData.append('file', file);
        formData.append('compact', compactMode.checked ? 'true' : 'false');
        formData.append('include_headers_footers', keepHeadersFooters.checked ? 'true' : 'false');

        try {
            const response = await fetch(`${API_URL}/convert`, {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                let message = `Conversion failed (HTTP ${response.status})`;
                try {
                    const errorData = await response.json();
                    if (errorData && errorData.detail) {
                        message = errorData.detail;
                    }
                } catch {
                    // Non-JSON error body
                }
                throw new Error(message);
            }

            const data = await response.json();
            apiStatus.className = 'status-pill online';
            apiStatus.querySelector('.status-text').textContent = 'API Online';
            showResult(data, file.name);
        } catch (error) {
            const msg = error.message === 'Failed to fetch'
                ? `Could not connect to backend at ${API_URL}. Make sure the FastAPI server is running.`
                : error.message;
            showAlert(msg, 'error');
            resetUI(false);
        }
    }

    function showResult(data, originalFileName) {
        currentFileName = data.filename || originalFileName.replace(/\.[^.]+$/, '') + '.md';

        dropzone.classList.add('hidden');
        loadingState.classList.add('hidden');
        dropzoneContent.classList.remove('hidden');
        resultArea.classList.remove('hidden');

        resultFileName.textContent = currentFileName;
        markdownOutput.value = data.markdown || '';

        if (data.warning) {
            showAlert(data.warning, 'warning');
        }

        if (data.stats) {
            statTokens.textContent = data.stats.tokens.toLocaleString();
            statSaved.textContent = data.stats.tokens_saved > 0
                ? `-${data.stats.reduction_pct}% (${data.stats.tokens_saved.toLocaleString()})`
                : '0%';
            statWords.textContent = data.stats.words.toLocaleString();
            statChars.textContent = data.stats.characters.toLocaleString();

            if (typeof data.stats.pages === 'number') {
                statPagesItem.classList.remove('hidden');
                statPages.textContent = data.stats.pages.toLocaleString();
            } else {
                statPagesItem.classList.add('hidden');
            }
        }

        setActiveTab('raw');
    }

    function resetUI(clearAlerts = true) {
        if (clearAlerts) clearAlert();
        dropzone.classList.remove('hidden');
        resultArea.classList.add('hidden');
        dropzoneContent.classList.remove('hidden');
        loadingState.classList.add('hidden');
        fileInput.value = '';
        markdownOutput.value = '';
        markdownPreview.innerHTML = '';
        lastUploadedFile = null;
        currentFileName = '';
    }

    // Live word/char updates if user edits Markdown manually
    markdownOutput.addEventListener('input', () => {
        const text = markdownOutput.value;
        statChars.textContent = text.length.toLocaleString();
        const words = text.trim() ? text.trim().split(/\s+/).length : 0;
        statWords.textContent = words.toLocaleString();
    });

    // Tabs: Raw vs Preview
    function setActiveTab(mode) {
        if (mode === 'preview') {
            tabRaw.classList.remove('active');
            tabPreview.classList.add('active');
            markdownOutput.classList.add('hidden');
            markdownPreview.innerHTML = renderMarkdownSafe(markdownOutput.value);
            markdownPreview.classList.remove('hidden');
        } else {
            tabPreview.classList.remove('active');
            tabRaw.classList.add('active');
            markdownPreview.classList.add('hidden');
            markdownOutput.classList.remove('hidden');
        }
    }

    tabRaw.addEventListener('click', () => setActiveTab('raw'));
    tabPreview.addEventListener('click', () => setActiveTab('preview'));

    // Copy to clipboard
    copyBtn.addEventListener('click', async () => {
        try {
            await navigator.clipboard.writeText(markdownOutput.value);
            const original = copyBtn.textContent;
            copyBtn.textContent = 'Copied!';
            setTimeout(() => {
                copyBtn.textContent = original;
            }, 1500);
        } catch {
            markdownOutput.select();
            document.execCommand('copy');
        }
    });

    // Download .md
    downloadBtn.addEventListener('click', () => {
        const text = markdownOutput.value;
        const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = currentFileName || 'converted.md';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    });

    resetBtn.addEventListener('click', () => resetUI(true));

    // Lightweight, XSS-safe local Markdown renderer for Preview tab
    function escapeHtml(str) {
        return str
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function renderInline(str) {
        let out = escapeHtml(str);
        out = out.replace(/`([^`]+)`/g, '<code>$1</code>');
        out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        out = out.replace(/(?<!\w)_([^_]+)_(?!\w)/g, '<em>$1</em>');
        out = out.replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, '<em>$1</em>');
        return out;
    }

    function renderMarkdownSafe(md) {
        if (!md || !md.trim()) {
            return '<p class="preview-empty">Nothing to preview.</p>';
        }
        const lines = md.split('\n');
        const html = [];
        let i = 0;

        while (i < lines.length) {
            const line = lines[i];
            const trimmed = line.trim();

            if (!trimmed) {
                i++;
                continue;
            }

            // Fenced code blocks
            if (trimmed.startsWith('```')) {
                const codeLines = [];
                i++;
                while (i < lines.length && !lines[i].trim().startsWith('```')) {
                    codeLines.push(escapeHtml(lines[i]));
                    i++;
                }
                i++; // closing fence
                html.push(`<pre><code>${codeLines.join('\n')}</code></pre>`);
                continue;
            }

            // Headings
            const hMatch = trimmed.match(/^(#{1,6})\s+(.+)$/);
            if (hMatch) {
                const level = hMatch[1].length;
                html.push(`<h${level}>${renderInline(hMatch[2])}</h${level}>`);
                i++;
                continue;
            }

            // Horizontal rule
            if (/^([-*_]\s*){3,}$/.test(trimmed)) {
                html.push('<hr>');
                i++;
                continue;
            }

            // Tables
            if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
                const tableLines = [];
                while (i < lines.length && lines[i].trim().startsWith('|') && lines[i].trim().endsWith('|')) {
                    tableLines.push(lines[i].trim());
                    i++;
                }
                if (tableLines.length >= 2) {
                    const parseRow = (row) => row.slice(1, -1).split('|').map((c) => c.trim());
                    const headers = parseRow(tableLines[0]);
                    const isSep = parseRow(tableLines[1]).every((c) => /^[:\-\s]+$/.test(c));
                    const bodyStart = isSep ? 2 : 1;
                    let tbl = '<div class="table-scroll"><table><thead><tr>';
                    headers.forEach((h) => { tbl += `<th>${renderInline(h)}</th>`; });
                    tbl += '</tr></thead><tbody>';
                    for (let r = bodyStart; r < tableLines.length; r++) {
                        tbl += '<tr>';
                        parseRow(tableLines[r]).forEach((cell) => {
                            tbl += `<td>${renderInline(cell)}</td>`;
                        });
                        tbl += '</tr>';
                    }
                    tbl += '</tbody></table></div>';
                    html.push(tbl);
                }
                continue;
            }

            // Unordered list
            if (/^[-*+]\s+/.test(trimmed)) {
                const items = [];
                while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
                    items.push(`<li>${renderInline(lines[i].replace(/^\s*[-*+]\s+/, ''))}</li>`);
                    i++;
                }
                html.push(`<ul>${items.join('')}</ul>`);
                continue;
            }

            // Ordered list
            if (/^\d+\.\s+/.test(trimmed)) {
                const items = [];
                while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
                    items.push(`<li>${renderInline(lines[i].replace(/^\s*\d+\.\s+/, ''))}</li>`);
                    i++;
                }
                html.push(`<ol>${items.join('')}</ol>`);
                continue;
            }

            // Paragraph
            const paraLines = [];
            while (
                i < lines.length &&
                lines[i].trim() &&
                !/^(#{1,6}\s|```|\||[-*+]\s|\d+\.\s)/.test(lines[i].trim())
            ) {
                paraLines.push(renderInline(lines[i].trim()));
                i++;
            }
            html.push(`<p>${paraLines.join('<br>')}</p>`);
        }

        return html.join('\n');
    }
});
