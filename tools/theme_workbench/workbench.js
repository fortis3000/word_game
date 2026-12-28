// Theme Workbench: edits a draft Theme, shows it on the real game in two frames, exports it.
// Loaded as a plain script. The game's own functions are called through each frame's window.
const VARIANTS = ['light', 'dark'];
const DRAFT_KEY = 'theme-workbench-draft';
const FONT_SAMPLE = 'Il1 O0 rn m · ÄÖÜß · Жж Щщ Ыы Ёё';
const FRAME_SIZES = { phone: [390, 700], desktop: [1024, 700] };
const SHIPPED = 'Shipped';

const byId = id => document.getElementById(id);
const frames = { light: byId('frame-light'), dark: byId('frame-dark') };

let tokens = {}; // token name -> what it is used for
let fonts = []; // {name, fallback, roles}
let presets = {}; // preset name -> {light, dark}
let pairs = []; // {foreground, background, minimum}
let shipped = null;
// A Theme is {heading, body, textSize, light: {token: color}, dark: {token: color}}.
let theme = null;
let base = SHIPPED; // the starting point of the draft
let currentState = null;

// --- theme.css ---

function parseThemeCss(css) {
    const root = css.match(/:root \{(.*?)\}/s)[1];
    const font = role => {
        const [, name, fallback] = root.match(new RegExp(`--font-${role}: '([^']+)', ([\\w-]+);`));
        // Keep a font that was written into the file by hand.
        if (!fonts.some(known => known.name === name)) fonts.push({ name, fallback, roles: [] });
        const known = fonts.find(({ name: other }) => other === name);
        if (!known.roles.includes(role)) known.roles.push(role);
        return name;
    };
    const colors = variant => {
        const block = css.match(new RegExp(`\\[data-theme="${variant}"\\] \\{(.*?)\\}`, 's'))[1];
        return Object.fromEntries(Object.keys(tokens).map(token => {
            return [token, block.match(new RegExp(`${token}: (#[0-9A-Fa-f]{6});`))[1]];
        }));
    };
    return {
        heading: font('heading'),
        body: font('body'),
        textSize: Number(root.match(/--text-size: ([\d.]+)%;/)[1]),
        light: colors('light'),
        dark: colors('dark'),
    };
}

function fontValue(name) {
    return `'${name}', ${fonts.find(font => font.name === name).fallback}`;
}

// The weights are the ones style.css uses.
function fontUrl({ heading, body }) {
    const family = (name, weights) => `family=${name.replaceAll(' ', '+')}:wght@${weights}`;
    const families = [family(body, '400;600;700')];
    if (heading !== body) families.unshift(family(heading, '600;700'));
    return `https://fonts.googleapis.com/css2?${families.join('&')}&display=swap`;
}

function buildThemeCss(source) {
    const colors = variant => Object.keys(tokens)
        .map(token => `    ${token}: ${source[variant][token]};`).join('\n');
    return `/* The Theme of the Web UI. Edit it with \`make theme-workbench\`, see docs/theme.md. */
@import url("${fontUrl(source)}");

:root {
    --font-heading: ${fontValue(source.heading)};
    --font-body: ${fontValue(source.body)};
    --text-size: ${source.textSize}%;
}

:root, :root[data-theme="light"] {
    color-scheme: light;
${colors('light')}
}

:root[data-theme="dark"] {
    color-scheme: dark;
${colors('dark')}
}
`;
}

// --- Contrast (WCAG 2.2) ---

function luminance(color) {
    const [red, green, blue] = [1, 3, 5].map(start => {
        const channel = parseInt(color.slice(start, start + 2), 16) / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrastRatio(first, second) {
    const [darker, lighter] = [luminance(first), luminance(second)].sort((a, b) => a - b);
    return (lighter + 0.05) / (darker + 0.05);
}

// Rounded down, so that a failing 4.499 is not shown as 4.50.
function formatRatio(ratio) {
    return (Math.floor(ratio * 100) / 100).toFixed(2);
}

// --- Draft ---

function copyOf(value) {
    return JSON.parse(JSON.stringify(value));
}

function sameColors(first, second) {
    return VARIANTS.every(variant => Object.keys(tokens).every(token => {
        return first[variant][token] === second[variant][token];
    }));
}

function baseColors() {
    return base === SHIPPED ? shipped : presets[base];
}

function isShipped() {
    return buildThemeCss(theme) === buildThemeCss(shipped);
}

function saveDraft() {
    if (isShipped()) localStorage.removeItem(DRAFT_KEY);
    else localStorage.setItem(DRAFT_KEY, JSON.stringify({ base, theme }));
}

function loadDraft() {
    try {
        const draft = JSON.parse(localStorage.getItem(DRAFT_KEY));
        const isColor = color => /^#[0-9A-F]{6}$/i.test(color);
        const offered = (name, role) => fonts.some(font => font.name === name && font.roles.includes(role));
        const complete = draft
            && (draft.base === SHIPPED || draft.base in presets)
            && offered(draft.theme.heading, 'heading')
            && offered(draft.theme.body, 'body')
            && Number.isFinite(draft.theme.textSize)
            && VARIANTS.every(v => Object.keys(tokens).every(t => isColor(draft.theme[v][t])));
        return complete ? draft : null;
    } catch (error) {
        console.warn('Ignoring an unreadable draft:', error);
        return null;
    }
}

function startFrom(name) {
    const losesEdits = name === SHIPPED ? !isShipped() : !sameColors(theme, baseColors());
    if (losesEdits && !window.confirm(`Discard your edits and start from ${name}?`)) return;
    base = name;
    theme = name === SHIPPED ? copyOf(shipped) : { ...theme, ...copyOf(presets[name]) };
    themeChanged();
}

function themeChanged() {
    saveDraft();
    renderEditor();
    VARIANTS.forEach(paintFrame);
}

// --- Editor ---

function element(tag, properties = {}, ...children) {
    const el = Object.assign(document.createElement(tag), properties);
    el.append(...children);
    return el;
}

function buildEditor() {
    [SHIPPED, ...Object.keys(presets)].forEach(name => {
        const btn = element('button', { type: 'button', textContent: name });
        btn.dataset.start = name;
        btn.addEventListener('click', () => startFrom(name));
        byId('start-buttons').append(btn);
    });

    Object.entries(tokens).forEach(([token, use]) => {
        const cells = VARIANTS.map(variant => element('td', {}, ...colorInputs(variant, token)));
        const head = element('th', { scope: 'row' }, token, element('span', { className: 'token-use' }, use));
        byId('color-rows').append(element('tr', {}, head, ...cells));
    });

    ['heading', 'body'].forEach(role => {
        fonts.filter(font => font.roles.includes(role)).forEach(font => {
            const radio = element('input', { type: 'radio', name: `${role}-font`, value: font.name });
            radio.addEventListener('change', () => {
                theme[role] = font.name;
                themeChanged();
            });
            const sample = element('span', { className: 'font-sample' }, FONT_SAMPLE);
            sample.style.fontFamily = fontValue(font.name);
            sample.style.fontWeight = role === 'heading' ? 700 : 400;
            byId(`${role}-fonts`).append(
                element('label', { className: 'font-option' }, radio, ` ${font.name}`, sample)
            );
        });
    });
    const families = fonts.map(({ name }) => `family=${name.replaceAll(' ', '+')}:wght@400;700`);
    loadFonts(document, `https://fonts.googleapis.com/css2?${families.join('&')}&display=swap`);

    byId('text-size').addEventListener('input', event => {
        theme.textSize = Number(event.target.value);
        themeChanged();
    });

    pairs.forEach(({ foreground, background, minimum }) => {
        const row = element('tr', {}, element('th', { scope: 'row' }, `${foreground} on ${background}`));
        row.append(element('td', {}, `${minimum}:1`));
        VARIANTS.forEach(variant => {
            const cell = element('td');
            cell.dataset.pair = `${variant} ${foreground} ${background}`;
            row.append(cell);
        });
        byId('contrast-rows').append(row);
    });

    byId('copy-btn').addEventListener('click', copyExport);
    byId('download-btn').addEventListener('click', downloadExport);
}

function colorInputs(variant, token) {
    const label = `${token} ${variant}`;
    const picker = element('input', { type: 'color', id: `pick-${variant}${token}` });
    const hex = element('input', { type: 'text', id: `hex-${variant}${token}`, className: 'hex', maxLength: 7 });
    picker.setAttribute('aria-label', `${label}, picker`);
    hex.setAttribute('aria-label', `${label}, #RRGGBB`);
    const change = event => {
        const color = event.target.value.trim().toUpperCase();
        const valid = /^#[0-9A-F]{6}$/.test(color);
        hex.setAttribute('aria-invalid', String(!valid));
        if (!valid) return; // still typing
        theme[variant][token] = color;
        themeChanged();
    };
    picker.addEventListener('input', change);
    hex.addEventListener('input', change);
    // Do not leave a half-typed value that looks like it is in use.
    hex.addEventListener('blur', renderEditor);
    return [picker, ' ', hex];
}

function renderEditor() {
    VARIANTS.forEach(variant => Object.keys(tokens).forEach(token => {
        const color = theme[variant][token];
        const hex = byId(`hex-${variant}${token}`);
        byId(`pick-${variant}${token}`).value = color.toLowerCase();
        if (hex.value.toUpperCase() !== color.toUpperCase()) hex.value = color;
        hex.setAttribute('aria-invalid', 'false');
    }));
    ['heading', 'body'].forEach(role => {
        document.querySelector(`input[name="${role}-font"][value="${theme[role]}"]`).checked = true;
    });
    byId('text-size').value = theme.textSize;
    byId('text-size-value').textContent = `${theme.textSize}%`;

    document.querySelectorAll('[data-start]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.start === base));
    });
    const edited = !sameColors(theme, baseColors()) || theme.textSize !== shipped.textSize
        || theme.heading !== shipped.heading || theme.body !== shipped.body;
    byId('draft-status').textContent = edited
        ? `Draft: ${base}, edited. It is kept in this browser until you start from another preset.`
        : `Showing ${base}, not edited.`;

    renderContrast();
    byId('export-css').value = buildThemeCss(theme);
}

function renderContrast() {
    const failures = [];
    VARIANTS.forEach(variant => pairs.forEach(({ foreground, background, minimum }) => {
        const colors = theme[variant];
        const ratio = contrastRatio(colors[foreground], colors[background]);
        const passes = ratio >= minimum;
        const cell = document.querySelector(`[data-pair="${variant} ${foreground} ${background}"]`);
        const sample = element('span', { className: 'sample', ariaHidden: 'true' }, 'Aa');
        sample.style.color = colors[foreground];
        sample.style.background = colors[background];
        const result = element('span', { className: passes ? 'pass' : 'fail' }, passes ? 'pass' : 'fail');
        cell.replaceChildren(sample, ` ${formatRatio(ratio)} `, result);
        if (!passes) failures.push(`${variant}: ${foreground} on ${background}`);
    }));
    byId('export-warning').className = failures.length ? 'fail' : '';
    byId('export-warning').textContent = failures.length
        ? `Too little contrast, and the automated tests will fail: ${failures.join('; ')}.`
        : 'Every pair meets its minimum.';
}

// --- Export ---

async function copyExport() {
    let copied = true;
    try {
        await navigator.clipboard.writeText(byId('export-css').value);
    } catch (error) {
        // No clipboard access, for example on a phone over plain HTTP.
        byId('export-css').select();
        copied = document.execCommand('copy');
    }
    byId('export-status').textContent = copied ? 'Copied.' : 'Copying is blocked here. Use Download.';
}

function downloadExport() {
    const url = URL.createObjectURL(new Blob([byId('export-css').value], { type: 'text/css' }));
    element('a', { href: url, download: 'theme.css' }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    byId('export-status').textContent = 'Downloaded.';
}

// --- Preview frames ---

function loadFonts(doc, url) {
    let link = doc.getElementById('workbench-fonts');
    if (!link) {
        link = doc.createElement('link');
        link.id = 'workbench-fonts';
        link.rel = 'stylesheet';
        doc.head.append(link);
    }
    if (link.href !== url) link.href = url;
}

// Set single properties: replacing the whole style would remove the game's --app-height.
function paintFrame(variant) {
    const doc = frames[variant].contentDocument;
    const { style } = doc.documentElement;
    Object.entries(theme[variant]).forEach(([token, color]) => style.setProperty(token, color));
    style.setProperty('--font-heading', fontValue(theme.heading));
    style.setProperty('--font-body', fontValue(theme.body));
    style.setProperty('--text-size', `${theme.textSize}%`);
    loadFonts(doc, fontUrl(theme));
}

function pinVariant(variant) {
    const root = frames[variant].contentDocument.documentElement;
    const pin = () => {
        if (root.dataset.theme !== variant) root.dataset.theme = variant;
    };
    pin();
    // theme.js in the frame would follow the device again.
    new MutationObserver(pin).observe(root, { attributeFilter: ['data-theme'] });
}

function loadFrame(variant) {
    return new Promise(resolve => {
        frames[variant].addEventListener('load', () => {
            pinVariant(variant);
            paintFrame(variant);
            if (currentState) showState(variant);
            resolve();
        });
        frames[variant].src = '/';
    });
}

function resizeFrames() {
    const [width, height] = FRAME_SIZES[chosen('width')];
    const preview = document.querySelector('.preview');
    VARIANTS.forEach(variant => {
        const box = frames[variant].parentElement;
        let scale = Math.min(1, box.parentElement.clientWidth / width);
        if (getComputedStyle(preview).position === 'sticky') {
            // Beside the editor the preview does not scroll, so it has to fit the window.
            const above = box.getBoundingClientRect().top - preview.getBoundingClientRect().top;
            const available = window.innerHeight - above - 24;
            scale = Math.min(scale, Math.max(0.4, available / height));
        }
        Object.assign(frames[variant].style, {
            width: `${width}px`, height: `${height}px`, transform: `scale(${scale})`,
        });
        // The border is part of the box.
        box.style.width = `${width * scale + 2}px`;
        box.style.height = `${height * scale + 2}px`;
    });
}

function chosen(name) {
    return document.querySelector(`input[name="${name}"]:checked`).value;
}

// --- Preview states ---

const WORDS = {
    en: ['mountain', 'coffee', 'freedom', 'neighborhood', 'rain'],
    de: ['Berg', 'Kaffee', 'Freiheit', 'Nachbarschaft', 'Regenschirm'],
    ru: ['гора', 'кофе', 'свобода', 'достопримечательность', 'дождь'],
};

// `game` is the window of one frame. Its functions are reachable, its let and const are not.
function showGame(game, changes = {}) {
    game.updateUI({
        current_words: WORDS[chosen('lang')], added_words: [], round_score: 0,
        total_score: 0, lives: 5, time_remaining: 120, ...changes,
    });
    game.stopTimer();
    show(game, 'game-area');
}

function show(game, screenId) {
    game.showScreen(game.document.getElementById(screenId));
}

function reveal(game, ...ids) {
    ids.forEach(id => game.document.getElementById(id).classList.remove('hidden'));
}

function text(game, key) {
    return game.getText(key, chosen('lang'));
}

// Like the `perks` that the server sends with every `state` message of a Live Duel.
const PERK_OFFER = { cost: 200, seconds: 10, available_in: 0 };
const PERKS_READY = {
    credits: 0,
    gold_positions: [],
    blocked: null,
    knocked_out_seconds: null,
    offers: { block_word: PERK_OFFER, knock_out: { ...PERK_OFFER, seconds: 5 }, extra_time: PERK_OFFER },
};

// drawPerks() reads `duel`, which only code running inside the frame can set.
function drawPerks(game, changes) {
    const state = {
        you: { perks: { ...PERKS_READY, ...changes }, game: { total_score: 270 } },
        opponent: { connected: true, finished: false },
    };
    const socket = '{ readyState: WebSocket.OPEN }';
    game.eval(`duel = { state: ${JSON.stringify(state)}, socket: ${socket}, pendingPerk: null, perkSeconds: 0 }`);
    try {
        game.drawPerks();
    } finally {
        game.eval('duel = null');
    }
}

function showDuelGame(game, statusKey, perks = {}, changes = {}) {
    showGame(game, { total_score: 270, lives: 4, ...changes });
    drawPerks(game, perks);
    game.updateTextContent('opponent-score', 180);
    game.updateTextContent('opponent-lives', 'x3');
    game.updateTextContent('opponent-time', '1:37');
    game.updateTextContent('opponent-status', statusKey ? text(game, statusKey) : '');
    reveal(game, 'opponent-strip', 'perk-bar');
}

function showDuelResult(game, result) {
    game.renderDuelResult({ your_score: 270, opponent_score: 180, ...result }, true);
    show(game, 'duel-result-screen');
}

const STATES = {
    'Start': game => game.showMainMenu(),
    'Language chosen': () => {},
    'Countdown': game => reveal(game, 'countdown-overlay'),
    'Game': game => showGame(game),
    'New words': game => showGame(game, {
        added_words: WORDS[chosen('lang')].slice(2), round_score: 270, total_score: 470,
    }),
    'Missed Guess': game => {
        showGame(game, { lives: 3 });
        game.showError();
    },
    'Typing': game => {
        showGame(game, { total_score: 90, lives: 1 });
        const input = game.document.getElementById('word-input');
        input.value = WORDS[chosen('lang')][0];
        input.dispatchEvent(new game.Event('input'));
    },
    'Toasts': game => {
        showGame(game);
        game.showToast(text(game, 'gameStarted'), 'info');
        game.showToast(text(game, 'duelCopied'), 'success');
        game.showToast(text(game, 'startError'), 'warning');
    },
    'How to Play': game => show(game, 'how-to-play-screen'),
    'Out of Lives': game => game.handleGameOver({ lives: 0, total_score: 470 }),
    'Time is up': game => game.handleGameOver({ lives: 2, total_score: 470, time_remaining: 0 }),
    'Summary': game => game.showSummaryScreen({ total_score: 470, words_found: 12 }),
    'Duel: invite': game => {
        game.document.getElementById('duel-link').value = 'https://example.com/?duel=0123456789abcdef';
        game.updateTextContent('duel-waiting-text', text(game, 'duelWaitingText'));
        reveal(game, 'duel-share-btn');
        show(game, 'duel-waiting-screen');
    },
    'Duel: join': game => show(game, 'duel-join-screen'),
    'Duel: notice': game => game.showDuelNotice('duelGone'),
    'Duel: countdown': game => reveal(game, 'countdown-overlay', 'duel-countdown-leave-btn'),
    'Duel: game': game => showDuelGame(game),
    'Duel: marked words': game => showDuelGame(game, null, {
        credits: 1,
        gold_positions: [0, 2],
        blocked: { position: 2, seconds_remaining: 8 },
        offers: { ...PERKS_READY.offers, block_word: { ...PERK_OFFER, available_in: 14 } },
    }, { added_words: WORDS[chosen('lang')].slice(0, 2), round_score: 90 }),
    'Duel: knocked out': game => {
        showDuelGame(game, null, { knocked_out_seconds: 5 });
        game.announcePerk({ perk: 'knock_out', by: 'opponent', seconds: 5 });
        game.announcePerk({ perk: 'extra_time', by: 'you', seconds: 10 });
    },
    'Duel: offline': game => {
        showDuelGame(game, 'duelOpponentOffline');
        reveal(game, 'duel-reconnecting');
    },
    'Duel: finished': game => {
        showDuelGame(game);
        game.document.getElementById('game-area').classList.add('duel-finished');
    },
    'Duel: leave': game => {
        showDuelGame(game);
        reveal(game, 'duel-leave-dialog');
    },
    'Duel: won': game => showDuelResult(game, { outcome: 'win', reason: 'forfeit' }),
    'Duel: lost': game => showDuelResult(game, { outcome: 'loss', reason: 'score' }),
};

const LAYERS = [
    'countdown-overlay', 'duel-countdown-leave-btn', 'opponent-strip', 'duel-reconnecting', 'duel-leave-dialog',
    'perk-bar', 'knock-out-notice',
];

function resetGame(game) {
    const doc = game.document;
    LAYERS.forEach(id => doc.getElementById(id).classList.add('hidden'));
    doc.getElementById('game-area').classList.remove('duel-finished', 'knocked-out');
    doc.getElementById('toast-container').replaceChildren();
    const input = doc.getElementById('word-input');
    input.value = '';
    input.classList.remove('input-error', 'shake');
    doc.getElementById('submit-btn').classList.remove('visible');
    game.showMainMenu();
    game.selectLanguage(chosen('lang'));
}

function showState(variant) {
    const game = frames[variant].contentWindow;
    // Without timers, short messages such as toasts stay visible.
    const { setTimeout: realSetTimeout } = game;
    game.setTimeout = () => 0;
    try {
        resetGame(game);
        STATES[currentState](game);
    } finally {
        game.setTimeout = realSetTimeout;
    }
}

function chooseState(name) {
    currentState = name;
    document.querySelectorAll('[data-state]').forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.state === name));
    });
    VARIANTS.forEach(showState);
}

function buildPreviewControls() {
    Object.keys(STATES).forEach(name => {
        const btn = element('button', { type: 'button', textContent: name });
        btn.dataset.state = name;
        btn.setAttribute('aria-pressed', 'false');
        btn.addEventListener('click', () => chooseState(name));
        byId('state-buttons').append(btn);
    });
    byId('lang-choice').addEventListener('change', () => chooseState(currentState));
    byId('width-choice').addEventListener('change', resizeFrames);
    window.addEventListener('resize', resizeFrames);
}

// --- Start ---

async function read(url) {
    const response = await fetch(url, { cache: 'no-store' });
    if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
    return response;
}

async function start() {
    ({ tokens, fonts, presets } = await (await read('presets.json')).json());
    pairs = await (await read('contrast_pairs.json')).json();
    shipped = parseThemeCss(await (await read('/css/theme.css')).text());

    const draft = loadDraft();
    theme = draft ? draft.theme : copyOf(shipped);
    base = draft ? draft.base : SHIPPED;

    localStorage.setItem('zoomHintShown', '1'); // keeps the game's own hint out of the previews
    buildEditor();
    buildPreviewControls();
    renderEditor();
    resizeFrames();
    await Promise.all(VARIANTS.map(loadFrame));
    chooseState('Game');
    document.body.dataset.ready = 'true';
}

start().catch(error => {
    byId('draft-status').textContent = `The workbench could not start: ${error.message}`;
    throw error;
});
