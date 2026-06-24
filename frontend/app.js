document.addEventListener('DOMContentLoaded', () => {
    const dropzone = document.getElementById('dropzone');
    const fileInput = document.getElementById('fileInput');
    const selectBtn = document.getElementById('selectBtn');
    const dropzoneContent = document.getElementById('dropzoneContent');
    const loadingState = document.getElementById('loadingState');
    const resultArea = document.getElementById('resultArea');
    const markdownOutput = document.getElementById('markdownOutput');
    const downloadBtn = document.getElementById('downloadBtn');
    const resetBtn = document.getElementById('resetBtn');
    const themeToggle = document.getElementById('themeToggle');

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

    // Handle button click
    selectBtn.addEventListener('click', () => {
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

    function handleFile(file) {
        if (!file.name.toLowerCase().endsWith('.pdf') && !file.name.toLowerCase().endsWith('.txt')) {
            alert('Please select a PDF or TXT file.');
            return;
        }

        uploadFile(file);
    }

    async function uploadFile(file) {
        // Show loading state
        dropzoneContent.classList.add('hidden');
        loadingState.classList.remove('hidden');

        const formData = new FormData();
        formData.append('file', file);

        try {
            const response = await fetch(`${window.ENV.API_URL}/convert`, {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.detail || 'Failed to convert file');
            }

            const data = await response.json();
            showResult(data.markdown, file.name);

        } catch (error) {
            alert(`Error: ${error.message}`);
            resetUI();
        }
    }

    let currentFileName = '';

    function showResult(markdown, originalFileName) {
        currentFileName = originalFileName.replace(/\.(pdf|txt)$/i, '.md');
        
        dropzone.classList.add('hidden');
        resultArea.classList.remove('hidden');
        markdownOutput.value = markdown;
    }

    function resetUI() {
        dropzone.classList.remove('hidden');
        resultArea.classList.add('hidden');
        dropzoneContent.classList.remove('hidden');
        loadingState.classList.add('hidden');
        fileInput.value = '';
        markdownOutput.value = '';
    }

    // Handle download
    downloadBtn.addEventListener('click', () => {
        const text = markdownOutput.value;
        const blob = new Blob([text], { type: 'text/markdown' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = currentFileName || 'converted.md';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    });

    // Handle reset
    resetBtn.addEventListener('click', resetUI);
});
