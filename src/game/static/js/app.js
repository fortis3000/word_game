const API_BASE = '/api/game';
let sessionId = null;
let selectedLang = null;

const startScreen = document.getElementById('start-screen');
const gameArea = document.getElementById('game-area');
const gameOverScreen = document.getElementById('game-over-screen');
const summaryScreen = document.getElementById('summary-screen');
const summaryBackBtn = document.getElementById('summary-back-btn');
const summaryScoreEl = document.getElementById('summary-score');
const summaryWordsFoundEl = document.getElementById('summary-words-found');
const wordInput = document.getElementById('word-input');
const startBtn = document.getElementById('start-btn');
const startActions = document.getElementById('start-actions');
const howToPlayBtn = document.getElementById('how-to-play-btn');
const howToPlayScreen = document.getElementById('how-to-play-screen');
const closeInstructionsBtn = document.getElementById('close-instructions-btn');
let previousActiveScreen = null;
const quitBtn = document.getElementById('quit-btn');
const restartBtn = document.getElementById('restart-btn');
const backToMenuBtn = document.getElementById('back-to-menu-btn');
const submitBtn = document.getElementById('submit-btn');
const infoBtn = document.getElementById('info-btn');
const shuffleBtn = document.getElementById('shuffle-btn');
const shareScoreBtnGameover = document.getElementById('share-score-btn-gameover');
const shareScoreBtnSummary = document.getElementById('share-score-btn-summary');

// Live Duel screens (behavior in duel.js)
const duelWaitingScreen = document.getElementById('duel-waiting-screen');
const duelJoinScreen = document.getElementById('duel-join-screen');
const duelNoticeScreen = document.getElementById('duel-notice-screen');
const duelResultScreen = document.getElementById('duel-result-screen');

const countdownOverlay = document.getElementById('countdown-overlay');
const countdownText = document.getElementById('countdown-text');

// Language Buttons
const langBtns = document.querySelectorAll('.lang-btn');

// UI Elements
const currentWordsList = document.getElementById('current-words-list');
const livesHeart = document.getElementById('lives-heart');
const livesCount = document.getElementById('lives-count');
const roundScoreEl = document.getElementById('round-score');
const totalScoreEl = document.getElementById('total-score');
const finalScoreEl = document.getElementById('final-score');
const timeRemainingEl = document.getElementById('time-remaining');
const toastContainer = document.getElementById('toast-container');

let timerInterval = null;
let currentTimeRemaining = 0;

const ERROR_VISIBLE_MS = 1500;
let errorTimer = null;

const TOAST_ICONS = {
    info: 'info', success: 'check', warning: 'triangle-alert', error: 'triangle-alert'
};

// Init — iOS viewport management
// On iOS Safari, the keyboard does NOT resize the layout viewport.
// position:fixed elements are anchored to the layout viewport, NOT the visual viewport.
// iOS scrolls the layout viewport upward to show the focused input — this causes
// the fixed body to scroll out of view. Our defense:
// 1. Size body to visualViewport.height so content fits above keyboard
// 2. NEVER set body.top (it would push content down, not up)
// 3. Prevent page scrolling via touchmove and scroll listeners
// 4. Force window.scrollTo(0,0) constantly to fight iOS's native scroll
function setViewportHeight() {
    requestAnimationFrame(() => {
        let vh = window.innerHeight;
        
        // Use the smallest available height to ensure we don't go under the keyboard
        if (window.visualViewport) {
            vh = window.visualViewport.height;
        }
        
        if (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.viewportHeight) {
            vh = Math.min(vh, window.Telegram.WebApp.viewportHeight);
        }
        
        document.documentElement.style.setProperty('--app-height', `${vh}px`);
        
        // Aggressively reset scroll to keep the app anchored at the top
        window.scrollTo(0, 0);
        document.documentElement.scrollTop = 0;
        document.body.scrollTop = 0;
    });
}

document.addEventListener('DOMContentLoaded', () => {
    
    // Telegram WebApp specific initializations
    if (window.Telegram && window.Telegram.WebApp) {
        window.Telegram.WebApp.expand();
        window.Telegram.WebApp.onEvent('viewportChanged', setViewportHeight);
    }
    
    setViewportHeight();
    if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', setViewportHeight);
        window.visualViewport.addEventListener('scroll', () => {
            // When iOS scrolls the visual viewport (keyboard opening), fight it
            window.scrollTo(0, 0);
        });
    }
    window.addEventListener('resize', setViewportHeight);
    
    // Block ALL page-level scrolling.
    // Allow scrolling inside .words-container and .scrollable-screen only.
    document.addEventListener('touchmove', (e) => {
        if (!e.target.closest('.words-container') && !e.target.closest('.scrollable-screen')) {
            e.preventDefault();
        }
    }, { passive: false });
    
    // Catch any scroll that sneaks through
    window.addEventListener('scroll', () => {
        window.scrollTo(0, 0);
    });

    // When input gets focus, iOS will try to scroll. Fight it after keyboard settles.
    wordInput.addEventListener('focusin', () => {
        setTimeout(() => {
            window.scrollTo(0, 0);
            document.documentElement.scrollTop = 0;
            document.body.scrollTop = 0;
        }, 100);
        // Second pass after keyboard animation completes
        setTimeout(() => {
            window.scrollTo(0, 0);
        }, 500);
    });

    langBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            selectLanguage(btn.dataset.lang);
        });
    });

    startBtn.addEventListener('click', startGame);
    howToPlayBtn.addEventListener('click', openHowToPlay);
    closeInstructionsBtn.addEventListener('click', closeHowToPlay);
    restartBtn.addEventListener('click', startGame);
    backToMenuBtn.addEventListener('click', showMainMenu);
    summaryBackBtn.addEventListener('click', showMainMenu);
    quitBtn.addEventListener('click', quitGame);
    submitBtn.addEventListener('click', submitWord);
    infoBtn.addEventListener('click', openHowToPlay);

    wordInput.addEventListener('input', () => {
        if (isValidInput(wordInput.value)) {
            submitBtn.classList.add('visible');
        } else {
            submitBtn.classList.remove('visible');
        }
    });

    shuffleBtn.addEventListener('click', shuffleWords);

    if (shareScoreBtnGameover) {
        shareScoreBtnGameover.addEventListener('click', () => shareScore(finalScoreEl.textContent));
    }
    if (shareScoreBtnSummary) {
        shareScoreBtnSummary.addEventListener('click', () => shareScore(summaryScoreEl.textContent));
    }

    // Check for auto-start parameters (seed + lang)
    const params = new URLSearchParams(window.location.search);
    const urlLang = params.get('lang');
    const duelId = params.get('duel');
    let autoStarted = false;

    if (duelId) {
        openDuelLink(duelId);
        autoStarted = true;
    } else if (urlLang && ['en', 'de', 'ru'].includes(urlLang)) {
        selectedLang = urlLang;

        markSelectedLanguage(urlLang);

        // Auto-click start logic
        updateStaticText(selectedLang);

        // Immediate start
        startGame();
        autoStarted = true;
    }

    wordInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            submitWord();
        }
    });

    // Initial Load
    if (!autoStarted) {
        showMainMenu();
    }

    // Desktop zoom hint (show once)
    const isTouchDevice = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
    if (!isTouchDevice && window.innerWidth > 768 && !localStorage.getItem('zoomHintShown')) {
        setTimeout(() => {
            const isMac = navigator.platform.toUpperCase().indexOf('MAC') >= 0;
            const key = isMac ? '⌘' : 'Ctrl';
            showToast(`Tip: Use ${key} + / ${key} − to scale the game to your liking`, 'info', 'lightbulb');
            localStorage.setItem('zoomHintShown', '1');
        }, 1500);
    }
});




// Pass null to select none.
function markSelectedLanguage(lang) {
    langBtns.forEach(btn => {
        btn.setAttribute('aria-pressed', String(btn.dataset.lang === lang));
    });
}

function selectLanguage(lang) {
    try {
        if (!lang) return;
        selectedLang = lang;

        markSelectedLanguage(lang);

        // Show start button and instruction
        if (startActions) {
            startActions.classList.remove('hidden');
            duelStartActions.classList.remove('hidden');
        } else {
            console.error('startActions element not found');
        }

        updateStaticText(selectedLang);
    } catch (e) {
        console.error('Error in selectLanguage:', e);
        if (typeof showToast === 'function') {
            showToast('Error selecting language: ' + e.message, 'error');
        }
    }
}

function updateStaticText(lang) {
    document.documentElement.lang = lang;

    // Main Screen
    if (startBtn) startBtn.textContent = getText('startBtn', lang);
    nameIconButton(howToPlayBtn, getText('howToPlayBtn', lang));

    // Tutorial
    updateTextContent('tutorial-title', getText('tutorialTitle', lang));
    const tutorialImg = document.getElementById('tutorial-img');
    if (tutorialImg) {
        tutorialImg.src = getText('tutorialImg', lang);
    }

    if (document.getElementById('main-title')) {
        document.getElementById('main-title').textContent = getText('mainTitle', lang);
    }

    // How to Play Modal
    updateTextContent('how-to-play-title', getText('howToPlayTitle', lang));
    updateTextContent('how-to-play-intro', getText('howToPlayIntro', lang));
    updateTextContent('how-to-play-rules-header', getText('howToPlayRulesHeader', lang));
    updateHTMLContent('how-to-play-rule1', getText('howToPlayRule1', lang));
    updateHTMLContent('how-to-play-rule2', getText('howToPlayRule2', lang));
    updateHTMLContent('how-to-play-rule3', getText('howToPlayRule3', lang));
    updateHTMLContent('how-to-play-rule4', getText('howToPlayRule4', lang));
    updateHTMLContent('how-to-play-rule5', getText('howToPlayRule5', lang));
    updateHTMLContent('how-to-play-rule6', getText('howToPlayRule6', lang));
    updateHTMLContent('how-to-play-outro', getText('howToPlayOutro', lang));

    // Game Area
    updateTextContent('game-title', getText('gameTitle', lang));

    // Labels
    updateTextContent('lives-label', getText('lives', lang));
    updateTextContent('time-label', getText('time', lang));
    updateTextContent('score-label', getText('score', lang));

    // buttons
    wordInput.placeholder = getText('placeholder', lang);
    wordInput.setAttribute('aria-label', getText('wordInputLabel', lang));

    // Game Over / Summary Static
    updateTextContent('final-score-label', getText('finalScore', lang));
    updateTextContent('summary-score-label', getText('totalScore', lang));
    updateTextContent('words-found-label', getText('wordsFound', lang));
    updateTextContent('summary-title', getText('sessionEnded', lang));

    // Action Buttons
    restartBtn.textContent = getText('playAgain', lang);
    backToMenuBtn.textContent = getText('mainMenu', lang);
    summaryBackBtn.textContent = getText('backToMenu', lang);
    closeInstructionsBtn.textContent = getText('back', lang);

    updateTextContent('share-score-label-gameover', getText('shareScore', lang));
    updateTextContent('share-score-label-summary', getText('shareScore', lang));

    // Icon buttons
    nameIconButton(shuffleBtn, getText('shuffleTooltip', lang));
    nameIconButton(infoBtn, getText('infoTooltip', lang));
    nameIconButton(quitBtn, getText('quit', lang));
    nameIconButton(submitBtn, getText('submit', lang));

    // Document Title
    document.title = getText('gameTitle', lang);

    // Countdown
    updateTextContent('countdown-label', getText('countdownLabel', lang));

    updateDuelText(lang);
}

function updateTextContent(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
}

// A tooltip alone is not a reliable name for screen readers.
function nameIconButton(btn, name) {
    btn.title = name;
    btn.setAttribute('aria-label', name);
}

function updateHTMLContent(id, html) {
    const el = document.getElementById(id);
    if (el) el.innerHTML = html;
}

const ALL_SCREENS = [
    startScreen, gameArea, gameOverScreen, summaryScreen, howToPlayScreen,
    duelWaitingScreen, duelJoinScreen, duelNoticeScreen, duelResultScreen
];

function showScreen(activeEl) {
    ALL_SCREENS.forEach(el => {
        if (el) el.classList.toggle('hidden', el !== activeEl);
    });
}

function showMainMenu() {
    stopTimer();
    showScreen(startScreen);

    selectedLang = null;
    startActions.classList.add('hidden');
    duelStartActions.classList.add('hidden');
    markSelectedLanguage(null);
}

async function openHowToPlay() {
    // Determine the current screen so we can go back
    previousActiveScreen = ALL_SCREENS.find(el => el && !el.classList.contains('hidden'));
    
    // Reset BEFORE showing to fight browser scroll restoration
    if (howToPlayScreen) {
        howToPlayScreen.scrollTop = 0;
    }
    
    showScreen(howToPlayScreen);
    
    // Force scroll to top
    if (howToPlayScreen) {
        howToPlayScreen.scrollTop = 0;
        howToPlayScreen.scrollIntoView({ behavior: 'instant', block: 'start' });
    }
    
    if (sessionId && previousActiveScreen === gameArea) {
        stopTimer(); // Pause client-side timer
        try {
            await fetch(`${API_BASE}/${sessionId}/pause`, { method: 'POST' });
        } catch (e) {
            console.warn('Could not pause game server-side', e);
        }
    }
}

async function closeHowToPlay() {
    if (howToPlayScreen) {
        howToPlayScreen.scrollTop = 0;
    }

    if (!previousActiveScreen) {
        showMainMenu();
        return;
    }

    showScreen(previousActiveScreen);
    
    if (sessionId && previousActiveScreen === gameArea) {
        startTimer(); // Resume client-side timer
        try {
            await fetch(`${API_BASE}/${sessionId}/resume`, { method: 'POST' });
        } catch (e) {
            console.warn('Could not resume game server-side', e);
        }
    }
    
    previousActiveScreen = null;
}



async function shuffleWords() {
    if (duel) {
        shuffleDuelWords();
        return;
    }

    if (!sessionId || shuffleBtn.disabled) {
        return;
    }

    // Optional: Optimistic check (though API will also check)
    // const currentScore = parseInt(totalScoreEl.textContent || '0');
    // if (currentScore < 200) ...

    try {
        const response = await fetch(`${API_BASE}/${sessionId}/shuffle`, {
            method: 'POST'
        });

        if (response.status === 400) {
            return;
        }

        if (!response.ok) throw new Error('Failed to shuffle');

        const gameState = await response.json();
        updateUI(gameState);
    } catch (error) {
        console.error('Error shuffling words:', error);
    }
}

function runCountdown(seconds) {
    return new Promise(resolve => {
        countdownOverlay.classList.remove('hidden');
        let count = seconds;
        countdownText.textContent = count;

        const interval = setInterval(() => {
            count--;
            if (count > 0) {
                countdownText.textContent = count;
            } else {
                clearInterval(interval);
                countdownOverlay.classList.add('hidden');
                resolve();
            }
        }, 1000);
    });
}

async function startGame() {
    if (!selectedLang) {
        showToast(getText('selectLangWarning', selectedLang), 'warning');
        return;
    }

    await runCountdown(3);

    try {
        const params = new URLSearchParams(window.location.search);
        const seed = params.get('seed');

        let url = `${API_BASE}/start?lang=${selectedLang}`;
        if (seed) {
            url += `&seed=${seed}`;
        }

        const response = await fetch(url, { method: 'POST' });
        if (!response.ok) throw new Error('Failed to start game');

        const data = await response.json();
        sessionId = data.session_id;

        wordInput.value = '';
        submitBtn.classList.remove('visible');

        updateUI(data.game_state);
        showScreen(gameArea);
        wordInput.focus();
    } catch (error) {
        console.error('Error starting game:', error);
        showToast(getText('startError', selectedLang), 'warning');
    }
}

async function quitGame() {
    if (duel) {
        requestDuelLeave();
        return;
    }

    stopTimer();
    if (!sessionId) {
        showMainMenu();
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/${sessionId}/stop`, { method: 'POST' });
        if (response.ok) {
            const stats = await response.json();
            showSummaryScreen(stats);
        } else {
            showMainMenu();
        }
    } catch (error) {
        console.warn('Error stopping game session:', error);
        showMainMenu();
        showToast(getText('stopError', selectedLang), 'error');
    } finally {
        sessionId = null;
    }
}

function showSummaryScreen(stats) {
    showScreen(summaryScreen);
    summaryScoreEl.textContent = stats.total_score;
    summaryWordsFoundEl.textContent = stats.words_found;
}

function showError() {
    clearTimeout(errorTimer); // of an earlier miss, which would hide this one too soon
    wordInput.classList.remove('input-error', 'shake');
    void wordInput.offsetWidth; // restarts the shake animation
    wordInput.classList.add('input-error', 'shake');
    errorTimer = setTimeout(() => {
        wordInput.classList.remove('input-error', 'shake');
    }, ERROR_VISIBLE_MS);
}

async function submitWord() {
    const word = wordInput.value;

    if (!isValidInput(word)) {
        showError();
        wordInput.focus();
        return;
    }

    if (duel) {
        submitDuelGuess(word);
        return;
    }

    if (!sessionId) return;

    try {
        const response = await fetch(`${API_BASE}/${sessionId}/play`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ word })
        });

        if (response.status === 400) {
            showError();
            wordInput.value = '';
            submitBtn.classList.remove('visible');
            wordInput.focus();
            return;
        }

        if (!response.ok) throw new Error('Failed to submit word');

        const gameState = await response.json();
        const removedCount = gameState.removed_words.length;

        updateUI(gameState);
        wordInput.value = '';
        submitBtn.classList.remove('visible');
        wordInput.focus();

        // Feedback Messages
        if (removedCount === 0) {
            showError();
        }

        if (gameState.game_over) {
            handleGameOver(gameState);
        }

    } catch (error) {
        console.error('Error submitting word:', error);
    }
}

function showToast(message, type = 'info', icon = TOAST_ICONS[type]) {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `<svg class="icon" aria-hidden="true"><use href="#icon-${icon}" /></svg>`;
    toast.append(message);

    toastContainer.appendChild(toast);

    setTimeout(() => {
        toast.classList.add('leaving');
        setTimeout(() => {
            toast.remove();
        }, 300);
    }, 3000);
}

function updateUI(state) {
    renderRound(state);
    updateStats(state);
}

const WORD_MARK_ICONS = [['gold', 'star'], ['blocked', 'lock']].map(([mark, icon]) => {
    return `<svg class="icon ${mark}-icon" aria-hidden="true"><use href="#icon-${icon}" /></svg>`;
}).join('');

// Redraw the Target Words and the points of the last round.
function renderRound(state) {
    currentWordsList.innerHTML = '';
    state.current_words.forEach(word => {
        const li = document.createElement('li');
        // CSS shows an icon while the word is marked in a Live Duel (drawWordMarks in duel.js).
        li.innerHTML = WORD_MARK_ICONS;
        li.append(word);
        li.className = 'word-item';

        if (state.added_words && state.added_words.includes(word)) {
            li.classList.add('new-word');
        }

        currentWordsList.appendChild(li);
    });

    roundScoreEl.textContent = state.round_score > 0 ? `+${state.round_score}` : '';
}

// Update score, clock, Lives and Shuffle without touching the board or the input.
function updateStats(state) {
    totalScoreEl.textContent = state.total_score;

    if (state.time_remaining !== undefined) {
        currentTimeRemaining = Math.floor(state.time_remaining);
        if (timeRemainingEl) timeRemainingEl.textContent = formatTime(currentTimeRemaining);
        startTimer();
    }

    if (livesHeart && livesCount) {
        const currentLives = state.lives !== undefined ? state.lives : 5;
        const totalLives = 5; // Assuming 5 is max lives
        const percentage = Math.max(0, (currentLives / totalLives) * 100);

        livesHeart.style.setProperty('--fill-percent', `${percentage}%`);
        livesCount.textContent = `x${currentLives}`;
    }

    if (shuffleBtn) {
        shuffleBtn.disabled = state.total_score < 200;
    }
}

function handleGameOver(state) {
    stopTimer();
    showScreen(gameOverScreen);
    finalScoreEl.textContent = state.total_score;

    const gameOverTitle = gameOverScreen.querySelector('h2');

    if (state.lives <= 0) {
        if (gameOverTitle) gameOverTitle.textContent = getText('outOfLivesMsg', selectedLang);
    } else if (state.time_remaining !== undefined && state.time_remaining <= 0) {
        if (gameOverTitle) gameOverTitle.textContent = getText('scoreMsg', selectedLang).replace('{score}', state.total_score);
    } else {
        if (gameOverTitle) gameOverTitle.textContent = getText('wonMsg', selectedLang);
    }
}

function shareScore(score) {
    const msg = getText('featureTelegramOnly', selectedLang) || 'Available only in Telegram';
    console.log("shareScore called with score:", score, "platform:", window.Telegram?.WebApp?.platform);

    if (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData) {
        const platform = window.Telegram.WebApp.platform || 'unknown';
        const isWebPlatform = ['web', 'weba', 'webk'].includes(platform);

        // If it's a web platform, we already know it probably won't support switchInlineQuery reliably
        if (isWebPlatform) {
            console.log("Prevented switchInlineQuery on web platform:", platform);
            showToast(msg, 'warning');
            return;
        }

        // Check if isSupported exists (added in later versions)
        if (window.Telegram.WebApp.isSupported) {
            if (!window.Telegram.WebApp.isSupported('switchInlineQuery')) {
                console.log("switchInlineQuery not supported according to isSupported()");
                showToast(msg, 'warning');
                return;
            }
        }

        try {
            const params = new URLSearchParams(window.location.search);
            const seed = params.get('seed') || 'random';

            // Format: score <score> <seed>
            const query = `score ${score} ${seed}`;

            console.log("Calling switchInlineQuery with:", query);
            window.Telegram.WebApp.switchInlineQuery(query, ['users', 'groups', 'channels']);
        } catch (e) {
            // We catch EVERYTHING here to ensure no library error leaks to the user
            console.warn("Caught Telegram WebApp error during share:", e);
            showToast(msg, 'warning');
        }
    } else {
        console.log("No Telegram initData found, showing fallback message.");
        showToast(msg, "warning");
    }
}

function formatTime(seconds) {
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${s < 10 ? '0' : ''}${s}`;
}

function startTimer() {
    if (timerInterval) clearInterval(timerInterval);
    timerInterval = setInterval(() => {
        currentTimeRemaining -= 1;
        if (currentTimeRemaining <= 0) {
            currentTimeRemaining = 0;
            clearInterval(timerInterval);
            if (timeRemainingEl) timeRemainingEl.textContent = "0:00";
        } else {
            if (timeRemainingEl) timeRemainingEl.textContent = formatTime(currentTimeRemaining);
        }
    }, 1000);
}

function stopTimer() {
    if (timerInterval) {
        clearInterval(timerInterval);
        timerInterval = null;
    }
}

function isValidInput(text) {
    if (!text) return false;

    // Split by non-letters (works for English, Russian, German)
    const words = text.match(/\p{L}+/gu) || [];
    if (words.length === 0) return false;

    // Rule: At least one word must have length > 2 and unique letters >= 2
    let hasValidWord = false;
    for (const word of words) {
        if (word.length > 2) {
            const uniqueLetters = new Set(word.toLowerCase());
            if (uniqueLetters.size >= 2) {
                hasValidWord = true;
                break;
            }
        }
    }
    return hasValidWord;
}
