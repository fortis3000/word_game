// Live Duel client — loaded after theme.js and app.js, whose screens and helpers it reuses.
// The server decides everything; this file only shows the last `state` message.
const DUEL_API_BASE = '/api/duel';
const DUEL_CLOSE = { BAD_TOKEN: 4401, UNKNOWN_DUEL: 4404, REPLACED: 4409 };
const DUEL_RECONNECT_DELAYS_MS = [500, 1000, 2000, 4000];
// After this long in the background, a socket that looks open may be dead.
const DUEL_STALE_AFTER_HIDDEN_MS = 5000;

// Costs and durations are not listed here: the server sends them with every `state`.
const PERKS = {
    block_word: { icon: 'lock', text: 'perkBlockWord' },
    knock_out: { icon: 'zap', text: 'perkKnockOut' },
    extra_time: { icon: 'timer', text: 'perkExtraTime' },
};

const duelStartActions = document.getElementById('duel-start-actions');
const duelCreateBtn = document.getElementById('duel-create-btn');
const duelJoinBtn = document.getElementById('duel-join-btn');
const duelShareBtn = document.getElementById('duel-share-btn');
const duelLinkInput = document.getElementById('duel-link');
const duelLeaveDialog = document.getElementById('duel-leave-dialog');
const duelCountdownLeaveBtn = document.getElementById('duel-countdown-leave-btn');
const duelReconnecting = document.getElementById('duel-reconnecting');
const opponentStrip = document.getElementById('opponent-strip');
const opponentScoreEl = document.getElementById('opponent-score');
const opponentLivesEl = document.getElementById('opponent-lives');
const opponentTimeEl = document.getElementById('opponent-time');
const opponentStatusEl = document.getElementById('opponent-status');
const perkBar = document.getElementById('perk-bar');
const perkBtns = perkBar.querySelectorAll('.perk-btn');
const knockOutNotice = document.getElementById('knock-out-notice');
const knockOutSecondsEl = document.getElementById('knock-out-seconds');

// The running duel, or null in solo play. See enterDuel() for its fields.
let duel = null;
// The duel behind an opened invite link, until the player joins it.
let invitedDuelId = null;
let duelHiddenAt = null;

document.addEventListener('DOMContentLoaded', () => {
    duelCreateBtn.addEventListener('click', createDuel);
    duelJoinBtn.addEventListener('click', joinDuel);
    duelShareBtn.addEventListener('click', shareDuelLink);
    document.getElementById('duel-copy-btn').addEventListener('click', copyDuelLink);
    document.getElementById('duel-cancel-btn').addEventListener('click', leaveDuel);
    duelCountdownLeaveBtn.addEventListener('click', leaveDuel);
    document.getElementById('duel-leave-confirm-btn').addEventListener('click', leaveDuel);
    document.getElementById('duel-leave-stay-btn').addEventListener('click', () => {
        duelLeaveDialog.classList.add('hidden');
    });
    document.querySelectorAll('.duel-menu-btn').forEach(btn => {
        btn.addEventListener('click', exitDuel);
    });

    // Keep the focus in the input. Otherwise a tap closes the on-screen keyboard.
    perkBar.addEventListener('mousedown', event => event.preventDefault());
    perkBtns.forEach(btn => {
        btn.addEventListener('click', () => pressPerk(btn.dataset.perk));
    });

    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            duelHiddenAt = Date.now();
            return;
        }
        const wasAway = duelHiddenAt && Date.now() - duelHiddenAt > DUEL_STALE_AFTER_HIDDEN_MS;
        duelHiddenAt = null;
        if (duel && !duel.stopped && (wasAway || !isDuelConnected())) connectDuel();
    });
    window.addEventListener('online', () => {
        if (duel && !duel.stopped) connectDuel();
    });
});

// --- Create, open and join ---

async function createDuel() {
    if (!selectedLang) return;
    duelCreateBtn.disabled = true;
    try {
        const response = await fetch(`${DUEL_API_BASE}?lang=${selectedLang}`, { method: 'POST' });
        if (!response.ok) {
            const key = response.status === 503 ? 'duelBusy' : 'duelError';
            showToast(duelText(key), 'warning');
            return;
        }
        const data = await response.json();
        enterDuel(data.duel_id, data.player_token);
    } catch (error) {
        console.error('Error creating duel:', error);
        showToast(duelText('duelError'), 'warning');
    } finally {
        duelCreateBtn.disabled = false;
    }
}

// Handles /?duel=<id>. Takes no seat: link previews must not use up the invitation.
async function openDuelLink(duelId) {
    selectedLang = browserLanguage();
    updateStaticText(selectedLang);

    const token = loadDuelToken(duelId);
    if (token) {
        enterDuel(duelId, token);
        return;
    }
    try {
        const response = await fetch(duelUrl(duelId));
        if (response.status === 404) {
            showDuelNotice('duelGone');
            return;
        }
        if (!response.ok) throw new Error('Failed to read duel');
        const info = await response.json();
        selectedLang = info.lang;
        updateStaticText(selectedLang);
        if (!info.joinable) {
            showDuelNotice(info.status === 'finished' ? 'duelGone' : 'duelFull');
            return;
        }
        invitedDuelId = duelId;
        showScreen(duelJoinScreen);
    } catch (error) {
        console.error('Error opening duel:', error);
        showDuelNotice('duelError');
    }
}

async function joinDuel() {
    if (!invitedDuelId) return;
    duelJoinBtn.disabled = true;
    try {
        const response = await fetch(`${duelUrl(invitedDuelId)}/join`, { method: 'POST' });
        if (response.status === 404 || response.status === 409) {
            showDuelNotice(response.status === 404 ? 'duelGone' : 'duelFull');
            return;
        }
        if (!response.ok) throw new Error('Failed to join duel');
        const data = await response.json();
        enterDuel(invitedDuelId, data.player_token);
    } catch (error) {
        console.error('Error joining duel:', error);
        showToast(duelText('duelError'), 'warning');
    } finally {
        duelJoinBtn.disabled = false;
    }
}

function enterDuel(duelId, token) {
    sessionId = null; // a finished solo session must not receive pause or stop
    duel = {
        id: duelId,
        token,
        socket: null,
        stopped: false, // true once reconnecting makes no sense
        attempts: 0,
        reconnectTimer: null,
        state: null, // the last `state` message
        view: null, // the last screen shown, so that updates never switch screens twice
        nextCommandId: 1,
        pending: null, // the Guess or Shuffle waiting for its answer
        pendingPerk: null, // the same for a Perk, which can be sent during a slow Guess
        perkTimer: null,
        perkSeconds: 0, // seconds shown since the last `state` message
        countdownTimer: null,
        opponentTimer: null,
        opponentSeconds: 0,
    };
    invitedDuelId = null;
    saveDuelToken(duelId, token);
    // Lets a reload return to the duel. The hash holds Telegram's launch data.
    history.replaceState(null, '', `/?duel=${duelId}${window.location.hash}`);

    duelLinkInput.value = `${window.location.origin}/?duel=${duelId}`;
    duelShareBtn.classList.toggle('hidden', !isInTelegram() && !navigator.share);
    updateTextContent('duel-waiting-text', duelText('duelConnecting'));
    showScreen(duelWaitingScreen);
    connectDuel();
}

// --- Connection ---

function isDuelConnected() {
    return Boolean(duel && duel.socket && duel.socket.readyState === WebSocket.OPEN);
}

function connectDuel() {
    clearTimeout(duel.reconnectTimer);
    dropDuelSocket();
    // Their answers, if any, were lost with the old connection.
    duel.pending = null;
    duel.pendingPerk = null;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const socket = new WebSocket(`${protocol}//${window.location.host}${duelUrl(duel.id)}/ws`);
    duel.socket = socket;

    socket.onopen = () => socket.send(JSON.stringify({ type: 'hello', token: duel.token }));
    socket.onmessage = event => {
        duel.attempts = 0;
        duelReconnecting.classList.add('hidden');
        handleDuelMessage(JSON.parse(event.data));
    };
    socket.onclose = event => handleDuelClose(event.code);
}

// Detach first, so that closing an old socket is not mistaken for a lost connection.
function dropDuelSocket() {
    const socket = duel.socket;
    if (!socket) return;
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
    duel.socket = null;
}

function handleDuelClose(code) {
    duel.socket = null;
    if (duel.stopped) return;

    if (code === DUEL_CLOSE.REPLACED) {
        endDuel();
        showDuelNotice('duelReplaced');
    } else if (code === DUEL_CLOSE.BAD_TOKEN || code === DUEL_CLOSE.UNKNOWN_DUEL) {
        forgetDuelToken(duel.id);
        endDuel();
        showDuelNotice('duelGone');
    } else {
        const last = DUEL_RECONNECT_DELAYS_MS.length - 1;
        const delay = DUEL_RECONNECT_DELAYS_MS[Math.min(duel.attempts, last)];
        duel.attempts += 1;
        duelReconnecting.classList.remove('hidden');
        drawPerks(); // unavailable until the connection is back
        duel.reconnectTimer = setTimeout(connectDuel, delay);
    }
}

function sendDuelCommand(command) {
    if (!isDuelConnected() || duel.pending) return;
    duel.pending = { ...command, id: duel.nextCommandId++ };
    duel.socket.send(JSON.stringify(duel.pending));
}

// Called by submitWord() and shuffleWords() in app.js.
function submitDuelGuess(word) {
    sendDuelCommand({ type: 'guess', word });
}

function shuffleDuelWords() {
    sendDuelCommand({ type: 'shuffle' });
}

function pressPerk(perk) {
    const refusal = perkRefusal(perk);
    if (refusal) {
        showDuelRefusal(refusal);
        return;
    }
    duel.pendingPerk = { type: 'perk', id: duel.nextCommandId++, perk };
    duel.socket.send(JSON.stringify(duel.pendingPerk));
    drawPerks();
}

// --- Messages ---

// Returns the command that this message answers, which is then no longer pending.
function takeAnsweredCommand(message) {
    const { pending, pendingPerk } = duel;
    if (pendingPerk && message.reply_to === pendingPerk.id) {
        duel.pendingPerk = null;
        return pendingPerk;
    }
    // The server cannot name the command when it could not read the message at all.
    if (pending && (message.reply_to === pending.id || message.code === 'bad_message')) {
        duel.pending = null;
        return pending;
    }
    return null;
}

function handleDuelMessage(message) {
    const answered = takeAnsweredCommand(message);

    if (message.type === 'error') {
        showDuelCommandError(message.code, answered);
        drawPerks(); // a refused Perk is no longer pending
    } else {
        renderDuel(message, answered);
    }
}

function showDuelCommandError(code, command) {
    if (code === 'internal_error') {
        // Nothing was lost, so keep the text for another try.
        showToast(duelText('submitError'), 'warning');
    } else if (code === 'knocked_out') {
        showDuelRefusal('perkKnockedOut', 'zap'); // the text stays for later
    } else if (code === 'word_blocked') {
        showError();
        showDuelRefusal('perkWordBlocked', 'lock');
    } else if (command && command.type === 'perk') {
        showDuelRefusal(code === 'not_enough_score' ? 'perkNotEnough' : 'perkUnavailable');
    } else if (command && command.type === 'guess' && code !== 'not_active') {
        showError();
        clearSubmittedWord(command.word);
    }
}

// Repeated attempts must not pile up the same message.
function showDuelRefusal(key, icon) {
    const text = duelText(key);
    const isShown = [...toastContainer.children].some(toast => toast.textContent === text);
    if (!isShown) showToast(text, 'warning', icon);
}

// The player may already be typing the next word.
function clearSubmittedWord(word) {
    if (wordInput.value !== word) return;
    wordInput.value = '';
    submitBtn.classList.remove('visible');
}

function renderDuel(state, answered) {
    const previous = duel.state;
    duel.state = state;
    if (state.lang !== selectedLang) {
        selectedLang = state.lang;
        updateStaticText(selectedLang);
    }

    if (state.result) {
        showDuelResult(state.result);
        return;
    }
    if (state.status !== 'countdown') hideDuelCountdown();

    if (state.status === 'waiting') {
        const key = state.opponent.joined ? 'duelWaitingOpponent' : 'duelWaitingText';
        updateTextContent('duel-waiting-text', duelText(key));
        showDuelView('waiting', duelWaitingScreen);
    } else if (state.status === 'countdown') {
        showDuelCountdown(state.countdown_remaining);
    } else if (state.status === 'active') {
        renderDuelGame(state, previous, answered);
    }
}

// Switch screens only on a change, so an update never closes How to Play.
function showDuelView(view, screen) {
    if (duel.view === view) return false;
    duel.view = view;
    showScreen(screen);
    return true;
}

function renderDuelGame(state, previous, answered) {
    const game = state.you.game;
    const previousGame = previous && previous.you.game;
    const sameWords = previousGame
        && previousGame.current_words.join('\n') === game.current_words.join('\n');

    // Neither an opponent update nor a Perk may redraw this player's board.
    const isRound = answered && answered.type !== 'perk';
    if (isRound || !sameWords) renderRound(game);
    updateStats(game);
    renderOpponent(state.opponent);
    renderPerks();
    if (state.perk_event) announcePerk(state.perk_event);

    if (showDuelView('active', gameArea)) {
        wordInput.value = '';
        submitBtn.classList.remove('visible');
        opponentStrip.classList.remove('hidden');
        perkBar.classList.remove('hidden');
        if (!state.you.finished) wordInput.focus();
    }
    if (answered && answered.type === 'guess') {
        clearSubmittedWord(answered.word);
        if (game.removed_words.length === 0) showError();
    }
    if (state.you.finished) {
        stopTimer();
        duelLeaveDialog.classList.add('hidden');
    }
    gameArea.classList.toggle('duel-finished', state.you.finished);
}

function renderOpponent(opponent) {
    opponentScoreEl.textContent = opponent.total_score;
    opponentLivesEl.textContent = `x${opponent.lives}`;
    duel.opponentSeconds = Math.floor(opponent.time_remaining);
    opponentTimeEl.textContent = formatTime(duel.opponentSeconds);

    let status = '';
    if (opponent.finished) status = duelText('duelOpponentFinished');
    else if (!opponent.connected) status = duelText('duelOpponentOffline');
    opponentStatusEl.textContent = status;

    clearInterval(duel.opponentTimer);
    if (opponent.finished) return;
    duel.opponentTimer = setInterval(() => {
        duel.opponentSeconds = Math.max(0, duel.opponentSeconds - 1);
        opponentTimeEl.textContent = formatTime(duel.opponentSeconds);
    }, 1000);
}

// --- Perks ---

// Restart the displayed countdowns from the last `state` message.
function renderPerks() {
    clearInterval(duel.perkTimer);
    duel.perkSeconds = 0;
    drawPerks();
    if (!duel.state.you.perks) return;
    duel.perkTimer = setInterval(() => {
        duel.perkSeconds += 1;
        drawPerks();
    }, 1000);
}

// Show the current Perk state on the existing elements. Never redraws words or the input.
function drawPerks() {
    const perks = duel.state && duel.state.you.perks;
    if (perks) perkBtns.forEach(btn => drawPerkButton(btn, perks));
    drawWordMarks(perks);

    const knockedOut = Boolean(perks && perks.knocked_out_seconds);
    gameArea.classList.toggle('knocked-out', knockedOut);
    knockOutNotice.classList.toggle('hidden', !knockedOut);
    if (knockedOut) knockOutSecondsEl.textContent = effectSeconds(perks.knocked_out_seconds);
}

function drawPerkButton(btn, perks) {
    const perk = btn.dataset.perk;
    const offer = perks.offers[perk];
    const name = duelText(PERKS[perk].text);
    const wait = perkWaitSeconds(offer);

    let price = perks.credits > 0 ? `×${perks.credits}` : String(offer.cost);
    if (wait > 0) price = duelText('perkWait').replace('{seconds}', wait);
    btn.querySelector('.perk-name').textContent = name;
    btn.querySelector('.perk-cost').textContent = price;
    btn.querySelector('.perk-credit').classList.toggle('hidden', wait > 0 || perks.credits === 0);

    const hint = duelText(`${PERKS[perk].text}Hint`).replace('{seconds}', offer.seconds);
    const cost = perks.credits > 0
        ? duelText('perkPriceCredit').replace('{credits}', perks.credits)
        : duelText('perkPricePoints').replace('{cost}', offer.cost);
    btn.title = `${name}: ${hint}. ${cost}`;
    btn.setAttribute('aria-label', btn.title);

    // Not `disabled`: a tap on a disabled button would close the on-screen keyboard.
    btn.setAttribute('aria-disabled', String(perkRefusal(perk) !== null));
    btn.classList.toggle('pending', Boolean(duel.pendingPerk && duel.pendingPerk.perk === perk));
}

// Mark Gold Words and the blocked word. Positions follow `current_words`, like the elements.
function drawWordMarks(perks) {
    [...currentWordsList.children].forEach((item, position) => {
        const isGold = Boolean(perks && perks.gold_positions.includes(position));
        const isBlocked = Boolean(perks && perks.blocked && perks.blocked.position === position);
        item.classList.toggle('gold-word', isGold);
        item.classList.toggle('blocked-word', isBlocked);
        // CSS shows it next to the lock, so that the text of the element stays the word.
        if (isBlocked) item.dataset.blocked = effectSeconds(perks.blocked.seconds_remaining);
        else delete item.dataset.blocked;

        if (isBlocked) item.title = duelText('perkBlockedWord');
        else if (isGold) item.title = duelText('perkGoldWord');
        else item.removeAttribute('title');
    });
}

// Why a Perk cannot be used now, as a text key, or null. The server has the last word.
function perkRefusal(perk) {
    if (!isDuelConnected()) return 'duelReconnecting';
    const { you, opponent } = duel.state;
    if (!you.perks) return 'perkUnavailable';
    if (you.perks.knocked_out_seconds) return 'perkKnockedOut';
    if (duel.pendingPerk) return 'perkPending';
    const offer = you.perks.offers[perk];
    const needsOpponent = perk !== 'extra_time';
    if (needsOpponent && (!opponent.connected || opponent.finished)) return 'perkUnavailable';
    if (perkWaitSeconds(offer) > 0) return 'perkUnavailable';
    if (you.perks.credits === 0 && you.game.total_score < offer.cost) return 'perkNotEnough';
    return null;
}

function perkWaitSeconds(offer) {
    return Math.max(0, Math.ceil(offer.available_in) - duel.perkSeconds);
}

// Only the server ends an effect, so the display never reaches 0 on its own.
function effectSeconds(seconds) {
    return Math.max(1, Math.ceil(seconds) - duel.perkSeconds);
}

function announcePerk({ perk, by, seconds }) {
    const { icon, text } = PERKS[perk];
    const message = duelText(`${text}By${by === 'you' ? 'You' : 'Opponent'}`)
        .replace('{seconds}', seconds);
    const isAttack = by === 'opponent' && perk !== 'extra_time';
    showToast(`${duelText(text)}: ${message}`, isAttack ? 'warning' : 'info', icon);
}

function showDuelCountdown(seconds) {
    clearInterval(duel.countdownTimer);
    let count = Math.max(1, Math.ceil(seconds));
    countdownText.textContent = count;
    countdownOverlay.classList.remove('hidden');
    duelCountdownLeaveBtn.classList.remove('hidden');
    // Only a display: the server decides when play starts.
    duel.countdownTimer = setInterval(() => {
        count = Math.max(1, count - 1);
        countdownText.textContent = count;
    }, 1000);
}

function hideDuelCountdown() {
    clearInterval(duel.countdownTimer);
    countdownOverlay.classList.add('hidden');
    duelCountdownLeaveBtn.classList.add('hidden');
}

// --- End ---

function showDuelResult(result) {
    renderDuelResult(result, duel.state.you.game !== null);
    forgetDuelToken(duel.id);
    endDuel();
    wordInput.blur(); // closes the on-screen keyboard
    showScreen(duelResultScreen);
}

function renderDuelResult(result, played) {
    const titles = { win: 'duelWin', loss: 'duelLoss', draw: 'duelDraw', none: 'duelNoWinner' };
    const reasons = {
        score: '',
        forfeit: result.outcome === 'win' ? 'duelOpponentForfeit' : 'duelOwnForfeit',
        abandoned: 'duelAbandoned',
        cancelled: 'duelCancelled',
        expired: 'duelExpired',
    };
    const reasonKey = reasons[result.reason];

    const trophy = document.getElementById('duel-result-trophy');
    trophy.classList.toggle('hidden', result.outcome !== 'win');
    updateTextContent('duel-result-title', duelText(titles[result.outcome]));
    updateTextContent('duel-result-reason', reasonKey ? duelText(reasonKey) : '');
    updateTextContent('duel-result-own', result.your_score);
    updateTextContent('duel-result-opponent', result.opponent_score);
    document.getElementById('duel-result-scores').classList.toggle('hidden', !played);
}

function showDuelNotice(key) {
    updateTextContent('duel-notice-text', duelText(key));
    showScreen(duelNoticeScreen);
}

// Called by quitGame() in app.js.
function requestDuelLeave() {
    if (duel.state && duel.state.you.finished) {
        leaveDuel(); // the score stands, so there is nothing to confirm
    } else {
        duelLeaveDialog.classList.remove('hidden');
    }
}

function leaveDuel() {
    if (!duel) return;
    duelLeaveDialog.classList.add('hidden');
    const connected = isDuelConnected();
    if (connected) duel.socket.send(JSON.stringify({ type: 'leave' }));

    const forfeits = duel.state && duel.state.status === 'active' && !duel.state.you.finished;
    if (forfeits && connected) return; // the server answers with the result
    forgetDuelToken(duel.id);
    exitDuel();
}

// Stop everything that belongs to the running duel. The caller shows the next screen.
function endDuel() {
    if (!duel) return;
    duel.stopped = true;
    clearTimeout(duel.reconnectTimer);
    clearInterval(duel.opponentTimer);
    clearInterval(duel.perkTimer);
    hideDuelCountdown();
    stopTimer();
    dropDuelSocket();
    duelReconnecting.classList.add('hidden');
    duelLeaveDialog.classList.add('hidden');
    opponentStrip.classList.add('hidden');
    perkBar.classList.add('hidden');
    knockOutNotice.classList.add('hidden');
    gameArea.classList.remove('duel-finished', 'knocked-out');
    duel = null;
}

function exitDuel() {
    endDuel();
    invitedDuelId = null;
    history.replaceState(null, '', `/${window.location.hash}`);
    showMainMenu();
}

// --- Sharing ---

async function shareDuelLink() {
    const url = duelLinkInput.value;
    const text = duelText('duelShareText');
    if (isInTelegram()) {
        const query = `url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`;
        try {
            window.Telegram.WebApp.openTelegramLink(`https://t.me/share/url?${query}`);
        } catch (error) {
            console.warn('Telegram could not share the link:', error);
            copyDuelLink();
        }
        return;
    }
    try {
        await navigator.share({ url, text });
    } catch (error) {
        if (error.name !== 'AbortError') copyDuelLink();
    }
}

async function copyDuelLink() {
    try {
        await navigator.clipboard.writeText(duelLinkInput.value);
    } catch (error) {
        // No clipboard access, for example over plain HTTP.
        duelLinkInput.select();
        if (!document.execCommand('copy')) return; // the selected link can be copied by hand
    }
    showToast(duelText('duelCopied'), 'success');
}

// --- Helpers ---

function duelUrl(duelId) {
    return `${DUEL_API_BASE}/${encodeURIComponent(duelId)}`;
}

function duelText(key) {
    return getText(key, selectedLang);
}

function browserLanguage() {
    const lang = (navigator.language || '').slice(0, 2).toLowerCase();
    return ['en', 'de', 'ru'].includes(lang) ? lang : 'en';
}

// Storage can be unavailable in private windows. The duel then works until a reload.
function saveDuelToken(duelId, token) {
    try {
        localStorage.setItem(`duel:${duelId}`, token);
    } catch (error) {
        console.warn('Could not store the duel seat:', error);
    }
}

function loadDuelToken(duelId) {
    try {
        return localStorage.getItem(`duel:${duelId}`);
    } catch (error) {
        return null;
    }
}

function forgetDuelToken(duelId) {
    try {
        localStorage.removeItem(`duel:${duelId}`);
    } catch (error) {
        console.warn('Could not remove the duel seat:', error);
    }
}

// Called by updateStaticText() in app.js.
function updateDuelText(lang) {
    const texts = {
        'duel-create-label': getText('duelCreate', lang),
        'duel-waiting-title': getText('duelTitle', lang),
        'duel-share-btn': getText('duelShare', lang),
        'duel-copy-btn': getText('duelCopy', lang),
        'duel-cancel-btn': getText('duelCancel', lang),
        'duel-countdown-leave-btn': getText('duelCancel', lang),
        'duel-join-title': getText('duelTitle', lang),
        'duel-join-text': getText('duelJoinText', lang),
        'duel-join-btn': getText('duelJoin', lang),
        'duel-notice-title': getText('duelTitle', lang),
        'duel-reconnecting': getText('duelReconnecting', lang),
        'opponent-label': getText('duelOpponent', lang),
        'opponent-lives-label': getText('lives', lang),
        'duel-finished-note': getText('duelFinishedNote', lang),
        'duel-leave-question': getText('duelLeaveQuestion', lang),
        'duel-leave-confirm-btn': getText('duelLeaveConfirm', lang),
        'duel-leave-stay-btn': getText('duelLeaveStay', lang),
        'duel-result-own-label': getText('duelYou', lang),
        'duel-result-opponent-label': getText('duelOpponent', lang),
        'knock-out-title': getText('perkKnockOutTitle', lang),
        'knock-out-text': getText('perkKnockOutText', lang),
    };
    Object.entries(texts).forEach(([id, text]) => updateTextContent(id, text));
    document.querySelectorAll('.duel-menu-btn').forEach(btn => {
        btn.textContent = getText('mainMenu', lang);
    });
    duelLinkInput.setAttribute('aria-label', getText('duelLinkLabel', lang));
}
