const codeInput = document.getElementById('code-input');
const languageSelect = document.getElementById('language-select');
const modeShortCheckbox = document.getElementById('mode-short');
const eli10Checkbox = document.getElementById('eli10');
const explainBtn = document.getElementById('explain-btn');
const outputDiv = document.getElementById('output');
const errorDiv = document.getElementById('error');
const loadingDiv = document.getElementById('loading');
const showMarkdownCheckbox = document.getElementById('show-markdown');

let _lastResult = null;
let _editor = null;
let _requestCounter = 0;

// Helper to get code value from CodeMirror (if initialized) or textarea
function getCodeValue() {
    if (_editor) return _editor.getValue();
    return codeInput.value;
}

explainBtn.addEventListener('click', async () => {
    const code = getCodeValue().trim();
    if (!code) {
        errorDiv.textContent = '❌ Please paste some code first!';
        outputDiv.innerHTML = '';
        return;
    }

    const language = languageSelect.value === 'auto' ? null : languageSelect.value;
    const mode = modeShortCheckbox.checked ? 'short' : 'detailed';
    const eli10 = eli10Checkbox.checked;

    errorDiv.textContent = '';
    outputDiv.innerHTML = '';

    // Request tracking so we only render latest responses
    const reqId = ++_requestCounter;

    // 1) Fetch local quick explanation first (fast) to show immediate result
    try {
        const localResp = await fetch('/api/explain_local', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code, language, mode, eli10 }),
        });
        if (localResp.ok) {
            const localData = await localResp.json();
            // Only display if this is still the latest request
            if (reqId === _requestCounter) {
                _lastResult = localData;
                displayResult(localData);
            }
        }
    } catch (err) {
        // ignore local explain errors; continue to AI fetch
        console.warn('local explain failed', err);
    }

    // 2) Fire AI explain via streaming endpoint and update when 'final' arrives
    loadingDiv.style.display = 'block';
    explainBtn.disabled = true;
    try {
        const streamResp = await fetch('/api/explain_stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code, language, mode, eli10 }),
        });

        if (!streamResp.ok) {
            const errorData = await streamResp.json();
            throw new Error(errorData.detail || 'Request failed');
        }

        const reader = streamResp.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';
        let finished = false;
        while (!finished) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            let idx;
            while ((idx = buffer.indexOf('\n\n')) !== -1) {
                const chunk = buffer.slice(0, idx);
                buffer = buffer.slice(idx + 2);
                const lines = chunk.split(/\n/);
                let event = null;
                let data = '';
                for (const line of lines) {
                    if (line.startsWith('event:')) event = line.slice(6).trim();
                    else if (line.startsWith('data:')) data += line.slice(5).trim();
                }
                if (!data) continue;
                let parsed = null;
                try { parsed = JSON.parse(data); } catch (e) { continue; }
                if (parsed.stage === 'final') {
                    if (reqId === _requestCounter) {
                        _lastResult = { language: parsed.language || 'Unknown', explanation: parsed.explanation, source: parsed.source || 'ai', notes: parsed.notes || [] };
                        displayResult(_lastResult);
                    }
                    finished = true;
                    break;
                }
                if (parsed.stage === 'error') {
                    throw new Error(parsed.detail || 'Stream error');
                }
                // ignore 'local' stage because we already displayed it earlier
            }
        }
        try { await reader.cancel(); } catch (e) { /* ignore */ }
    } catch (err) {
        errorDiv.textContent = `❌ Error: ${err.message}`;
    } finally {
        loadingDiv.style.display = 'none';
        explainBtn.disabled = false;
    }
});

// Initialize editor (Monaco preferred, CodeMirror fallback)
function _initEditor() {
    // Try Monaco first
    if (window.__monaco_ready && typeof monaco !== 'undefined') {
        try { _initMonaco(); return; } catch (e) { console.warn('Monaco init failed', e); }
    }

    // If Monaco loader exists but not ready yet, wait briefly
    if (typeof require === 'function' && !window.__monaco_ready) {
        const wait = setInterval(() => {
            if (window.__monaco_ready && typeof monaco !== 'undefined') {
                clearInterval(wait);
                try { _initMonaco(); } catch (e) { console.warn('Monaco init failed', e); _initCodeMirror(); }
            }
        }, 200);
        // fallback to CodeMirror if Monaco doesn't become ready soon
        setTimeout(() => {
            if (!_editor) _initCodeMirror();
            clearInterval(wait);
        }, 2500);
        return;
    }

    // Otherwise fallback to CodeMirror
    _initCodeMirror();
}

function _initMonaco() {
    const container = document.getElementById('code-editor');
    if (!container) throw new Error('Monaco container not found');
    // create editor
    _editor = monaco.editor.create(container, {
        value: codeInput.value || '',
        language: mapLanguageToMonacoMode(languageSelect.value),
        theme: 'vs-dark',
        automaticLayout: true,
        minimap: { enabled: false },
        fontFamily: 'Consolas, "Courier New", monospace',
        fontSize: 13,
    });
    // Ctrl+Enter to submit
    try {
        _editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter, () => explainBtn.click());
    } catch (e) { /* ignore if Key constants not available */ }

    languageSelect.addEventListener('change', () => {
        const mode = mapLanguageToMonacoMode(languageSelect.value);
        try { monaco.editor.setModelLanguage(_editor.getModel(), mode); } catch (e) { }
    });
}

function _initCodeMirror() {
    if (typeof CodeMirror === 'undefined') return;
    _editor = CodeMirror.fromTextArea(codeInput, {
        lineNumbers: true,
        mode: 'python',
        theme: 'dracula',
        indentUnit: 4,
        tabSize: 4,
        viewportMargin: Infinity,
    });
    // Allow Ctrl+Enter in the editor
    _editor.setOption('extraKeys', {
        'Ctrl-Enter': () => explainBtn.click(),
    });
    // Update editor mode when language changes
    languageSelect.addEventListener('change', () => {
        const lang = languageSelect.value || 'auto';
        const mode = mapLanguageToCmMode(lang);
        try { _editor.setOption('mode', mode); } catch (e) { }
    });
}

function mapLanguageToCmMode(lang) {
    if (!lang || lang === 'auto') return 'text/plain';
    const m = lang.toLowerCase();
    if (m === 'python') return 'python';
    if (m === 'javascript' || m === 'typescript') return 'javascript';
    if (m === 'java' || m === 'c/c++' || m === 'c#') return 'text/x-csrc';
    if (m === 'html') return 'xml';
    if (m === 'css') return 'css';
    if (m === 'sql') return 'sql';
    if (m === 'php') return 'php';
    if (m === 'bash') return 'shell';
    if (m === 'go') return 'go';
    if (m === 'rust') return 'rust';
    return 'text/plain';
}

function mapLanguageToMonacoMode(lang) {
    if (!lang || lang === 'auto') return 'plaintext';
    const m = lang.toLowerCase();
    if (m === 'python') return 'python';
    if (m === 'javascript') return 'javascript';
    if (m === 'typescript') return 'typescript';
    if (m === 'java') return 'java';
    if (m === 'c/c++' || m === 'c++' || m === 'c') return 'cpp';
    if (m === 'c#' || m === 'csharp') return 'csharp';
    if (m === 'html') return 'html';
    if (m === 'css') return 'css';
    if (m === 'sql') return 'sql';
    if (m === 'php') return 'php';
    if (m === 'bash' || m === 'sh' || m === 'shell') return 'shell';
    if (m === 'go') return 'go';
    if (m === 'rust') return 'rust';
    return 'plaintext';
}

// Try to initialize editor on load
try { _initEditor(); } catch (e) { console.warn('Editor init failed', e); }

function displayResult(data) {
    const source = (data.source === 'openai' || data.source === 'gemini') ? '🤖 AI Powered' : '📚 Local Explanation';
    const notes = data.notes.length > 0 ? `<p class="notes"><strong>📌 Notes:</strong> ${data.notes.join(' | ')}</p>` : '';

    const showRaw = showMarkdownCheckbox && showMarkdownCheckbox.checked;
    const explanationHtml = showRaw
        ? `<pre class="raw-markdown">${escapeHtml(data.explanation)}</pre>`
        : renderExplanation(data.explanation);

    outputDiv.innerHTML = `
        <div class="result">
            <p class="language">Language: <strong>${escapeHtml(data.language)}</strong> | Source: <strong>${escapeHtml(source)}</strong></p>
            ${notes}
            <div class="controls-inline">
                <button class="copy-btn">Copy</button>
                <button class="speak-btn">🔊 Speak</button>
            </div>
            <div class="explanation">${explanationHtml}</div>
        </div>
    `;

    // Highlight any code blocks inside the explanation
    try {
        document.querySelectorAll('pre.code-block code').forEach((el) => {
            // add hljs class for auto language detection
            el.classList.add('hljs');
            if (typeof hljs !== 'undefined') hljs.highlightElement(el);
        });
    } catch (e) {
        console.warn('Highlighting failed', e);
    }

    // attach copy and speak button behavior
    try {
        const copyBtn = outputDiv.querySelector('.copy-btn');
        const speakBtn = outputDiv.querySelector('.speak-btn');
        if (copyBtn) {
            copyBtn.addEventListener('click', async () => {
                try {
                    await navigator.clipboard.writeText(data.explanation || '');
                    copyBtn.textContent = 'Copied';
                    setTimeout(() => { copyBtn.textContent = 'Copy'; }, 1200);
                } catch (e) {
                    console.warn('Copy failed', e);
                }
            });
        }
        if (speakBtn) {
            speakBtn.addEventListener('click', () => {
                try {
                    if ('speechSynthesis' in window) {
                        window.speechSynthesis.cancel();
                        const txt = (data.explanation || '').replace(/```[\s\S]*?```/g, '');
                        const ut = new SpeechSynthesisUtterance(txt);
                        ut.rate = 1;
                        ut.pitch = 1;
                        window.speechSynthesis.speak(ut);
                    } else {
                        alert('Speech synthesis not supported in this browser.');
                    }
                } catch (e) {
                    console.warn('Speak failed', e);
                }
            });
        }
    } catch (e) { console.warn('attach controls failed', e); }
}

// re-render when toggling the markdown checkbox
if (showMarkdownCheckbox) {
    showMarkdownCheckbox.addEventListener('change', () => {
        if (_lastResult) displayResult(_lastResult);
    });
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/\"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function renderExplanation(md) {
    if (!md) return '';
    md = md.replace(/\r\n/g, '\n');

    const sectionPattern = /(?:\n|^)\s*(?:#+\s*)?(\d+)\.\s*(Summary|Step-by-step explanation|Variables & functions explanation|Errors \(if any\)|Improved Code \(if needed\))\s*\n([\s\S]*?)(?=(?:\n\s*(?:#+\s*)?(?:\d+\.\s*(?:Summary|Step-by-step explanation|Variables & functions explanation|Errors \(if any\)|Improved Code \(if needed\)))|\s*$))/gi;
    let match;
    const sections = [];
    while ((match = sectionPattern.exec(md)) !== null) {
        sections.push({ num: match[1], title: match[2], body: match[3].trim() });
    }

    if (sections.length === 0) {
        return '<div class="explanation-body">' + escapeHtml(md).replace(/\n/g, '<br>') + '</div>';
    }

    let html = '';
    for (const s of sections) {
        const cls = 'section-' + s.num;
        html += `<div class="section ${cls}">`;
        html += `<h3>${escapeHtml(s.title)}</h3>`;
        html += `<div class="section-body">${convertBody(s.body)}</div>`;
        html += `</div>`;
    }
    return html;
}

function convertBody(body) {
    const codeBlockRegex = /```(?:([\w-]+)?\n)?([\s\S]*?)```/g;
    let cursor = 0;
    let out = '';
    let m;
    while ((m = codeBlockRegex.exec(body)) !== null) {
        const before = body.slice(cursor, m.index);
        out += convertInline(before);
        const code = m[2];
        out += `<pre class="code-block"><code>${escapeHtml(code)}</code></pre>`;
        cursor = codeBlockRegex.lastIndex;
    }
    out += convertInline(body.slice(cursor));
    return out;
}

function convertInline(raw) {
    const text = raw.trim();
    if (!text) return '';
    const lines = text.split('\n');
    if (lines.every(l => /^\s*[-*]\s+/.test(l))) {
        const items = lines.map(l => '<li>' + escapeHtml(l.replace(/^\s*[-*]\s+/, '')) + '</li>').join('');
        return '<ul>' + items + '</ul>';
    }
    let s = escapeHtml(text);
    s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
    const paras = s.split(/\n\s*\n/).map(p => '<p>' + p.replace(/\n/g, '<br>') + '</p>').join('');
    return paras;
}

// Allow Ctrl+Enter to submit
codeInput.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.key === 'Enter') {
        explainBtn.click();
    }
});
