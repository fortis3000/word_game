# Call Diagrams (Sequence Flows)

This document is the Single Source of Truth (SSOT) for concrete runtime and operational call sequences across the **Word Similarity Game**. All routes, classes, and method names match `src/game/`, `src/embedding_service/`, `src/evaluation/`, `src/shared/`, `src/data/`, `src/telegram_bot/`, and `scripts/`. For endpoint schemas and error codes see [API, Data & Metrics Reference](api-and-data.md).

## 1. Service Startup and Static Asset Cache Stamping

Illustrates the FastAPI `lifespan` boot sequence for both the **Game API** (`src/game/api.py`) and the **Embedding Service** (`src/embedding_service/main.py`).

```mermaid
sequenceDiagram
    autonumber
    participant GameUvicorn as Uvicorn (Game API)
    participant Stamp as scripts/stamp_cache.py
    participant GM as GameManager
    participant Loader as src/data/loader.py
    participant Client as EmbeddingClient
    participant EmbUvicorn as Uvicorn (Embedding Service)
    participant EmbSvc as EmbeddingService
    participant EmbStore as src/data/embeddings.py

    rect rgb(235, 245, 255)
        Note over EmbUvicorn,EmbStore: Embedding Service Lifespan Startup
        EmbUvicorn->>EmbSvc: lifespan() -> EmbeddingService()
        EmbUvicorn->>EmbSvc: await load_model()
        EmbSvc->>Loader: load_config(CONFIG_PATH)
        EmbSvc->>EmbSvc: SentenceTransformer(MODEL_PATH, device="cpu", truncate_dim=768, local_files_only=True)
        EmbUvicorn->>EmbSvc: load_precomputed_embeddings()
        EmbSvc->>EmbStore: load_configured_embeddings(config, EMBEDDINGS_PATH, require_precomputed)
        EmbStore-->>EmbSvc: Immutable EmbeddingStore
        EmbSvc->>EmbSvc: Build write-protected float32 NumPy matrix + word_to_index
        EmbUvicorn-->>EmbUvicorn: app.state.embedding_service ready
    end

    rect rgb(240, 252, 240)
        Note over GameUvicorn,Client: Game API Lifespan Startup
        GameUvicorn->>Stamp: stamp_cache.main()
        Stamp->>Stamp: Compute 8-char MD5 for theme.css, style.css, theme.js, app.js, duel.js, translations.js and update index.html
        GameUvicorn->>GM: GameManager()
        GM->>Loader: load_config("configs/config.yaml")
        loop For each configured language (en, de, ru)
            GM->>Loader: load_words(dict_path)
            Loader-->>GM: dict[int, str]
        end
        GameUvicorn->>Client: EmbeddingClient(EMBEDDING_SERVICE_URL)
        GameUvicorn->>Client: await __aenter__() (open httpx.AsyncClient)
        GameUvicorn-->>GameUvicorn: app.state.game_manager, embedding_client and duel_manager ready
    end
```

## 2. Start Game Session

Illustrates starting a Solo or seeded **PvP Challenge** **Game Session** from the Web UI.

```mermaid
sequenceDiagram
    autonumber
    participant UI as Web UI (app.js)
    participant MW as FastAPI Middleware
    participant API as Game API (start_game)
    participant GM as GameManager
    participant WM as WordManager
    participant WG as WordGame

    UI->>UI: runCountdown(3)
    UI->>MW: POST /api/game/start?lang=en&seed=<optional>
    MW->>API: Forward request
    API->>GM: await create_game(lang, seed)
    alt Language missing in self.words
        GM->>GM: Warn and fall back to first available language
    end
    GM->>WM: WordManager(word_dict, target_words_count=5)
    GM->>WM: init_game(seed=seed)
    WM->>WM: rng = random.Random(seed), shuffle(sorted(all_ids)), deal 5 Target Words, start timer
    GM-->>API: (session_id, word_manager)
    API->>WG: WordGame(word_manager, embedding_client, similarity_threshold=0.6)
    API->>GM: manager.games[session_id] = game
    API-->>MW: 200 OK StartGameResponse (session_id, initial GameState)
    MW->>MW: Record http_requests_total and http_request_duration_seconds
    MW-->>UI: 200 OK JSON
    UI->>UI: Store sessionId, updateUI(), showScreen(gameArea), startTimer()
```

## 3. Play Round and Store-First Similarity Resolution

Illustrates submitting a **Guess**, metrics instrumentation, store-first resolution in the **Embedding Service**, and game-rule evaluation in `WordManager.process_guess()`.

```mermaid
sequenceDiagram
    autonumber
    participant UI as Web UI (app.js)
    participant MW as metrics_middleware
    participant API as Game API (play_round)
    participant WG as WordGame
    participant EC as EmbeddingClient
    participant EmbAPI as Embedding Service (/v1/get_similarity)
    participant EmbSvc as EmbeddingService.resolve_embeddings
    participant WM as WordManager

    UI->>UI: Validate isValidInput(word)
    UI->>MW: POST /api/game/{session_id}/play {"word": "<guess>"}
    MW->>API: Forward request
    alt session_id not in manager.games
        API->>API: game_errors_total(session_not_found).inc()
        API-->>MW: 404 HTTPException ("Game session not found")
        MW-->>UI: 404 Not Found
    else Session exists
        API->>API: processed_word = word.strip().lower()
        API->>API: game_words_submitted_total.inc() and JSON log
        API->>WG: await play_round(processed_word)
        WG->>WM: get_current_words()
        WM-->>WG: target_words (up to 5 strings)
        WG->>EC: await get_similarities(processed_word, target_words)
        EC->>EmbAPI: POST /v1/get_similarity {text1, text2, model, encoding_format} (timeout=10s)
        EmbAPI->>EmbSvc: await resolve_embeddings([text1, *text2])
        EmbSvc->>EmbSvc: O(1) lookup in _word_to_index for every input string
        alt All strings hit Pre-Calculated Embeddings store
            EmbSvc-->>EmbAPI: Slice _precomputed_matrix[resolved_indices] (0 model.encode calls)
        else One or more unique misses (typically unseen Guess)
            EmbSvc->>EmbSvc: await asyncio.to_thread(model.encode, unique_misses, normalize_embeddings=True)
            EmbSvc-->>EmbAPI: Assemble combined float32 matrix in original input order
        end
        EmbAPI->>EmbAPI: similarities = (embedding1 @ embedding2.T)[0].tolist()
        EmbAPI-->>EC: 200 OK SimilarityResponse {similarity_score: [...]}
        EC-->>WG: list[float]
        WG->>WM: process_guess(similarities, threshold=0.6, max_remove=3)
        alt Any score > 0.98
            WM-->>WG: Raise ValueError ("Word is already on screen or too similar...")
            WG-->>API: Propagate ValueError
            API->>API: game_errors_total(invalid_move).inc()
            API-->>MW: 400 Bad Request
            MW-->>UI: 400 Bad Request (shake input box)
        else Upstream / unexpected failure
            API->>API: game_errors_total(internal_error).inc()
            API-->>MW: 500 Internal Server Error
            MW-->>UI: 500 Internal Server Error
        else Valid guess evaluated
            WM->>WM: Clear up to 3 words >= 0.6 (+2s Bonus Time/word, refill Deck) OR decrement Lives by 1
            WM-->>WG: (removed_words, added_words, round_score)
            WG-->>API: GameState (with game_over = is_game_over())
            API-->>MW: 200 OK GameState
            MW->>MW: Record http_requests_total and http_request_duration_seconds
            MW-->>UI: 200 OK GameState
        end
    end
```

## 4. Session Controls (Shuffle, Pause, Resume, Stop)

Illustrates non-guess session lifecycle mutations driven by the Web UI toolbar and How to Play modal.

```mermaid
sequenceDiagram
    autonumber
    participant UI as Web UI (app.js)
    participant API as Game API (src/game/api.py)
    participant GM as GameManager
    participant WG as WordGame
    participant WM as WordManager

    opt Player clicks Shuffle (cost 200 points)
        UI->>API: POST /api/game/{session_id}/shuffle
        API->>WG: await shuffle_words()
        WG->>WM: shuffle_active_words()
        alt total_score < 200
            WM-->>API: Raise ValueError -> 400 Bad Request
            API-->>UI: 400 Bad Request
        else total_score >= 200
            WM->>WM: total_score -= 200, clear current_words, draw replacements from Deck
            WG-->>API: GameState (similarities={}, round_score=0)
            API-->>UI: 200 OK GameState
        end
    end

    opt Player opens and closes How to Play during active game
        UI->>UI: stopTimer()
        UI->>API: POST /api/game/{session_id}/pause
        API->>WG: pause() -> WM.pause_game()
        API-->>UI: 200 OK {"status": "paused"}
        UI->>UI: User reads instructions and clicks Back
        UI->>UI: startTimer()
        UI->>API: POST /api/game/{session_id}/resume
        API->>WG: resume() -> WM.resume_game() (accumulates total_paused_time)
        API-->>UI: 200 OK {"status": "resumed"}
    end

    opt Player clicks Quit
        UI->>UI: stopTimer()
        UI->>API: POST /api/game/{session_id}/stop
        API->>API: words_found = max(0, len(seen_words) - len(current_words))
        API->>GM: del manager.games[session_id]
        API-->>UI: 200 OK {"total_score", "words_found", "session_id"}
        UI->>UI: sessionId = null, showSummaryScreen(stats)
    end
```

## 5. Telegram Bot Interactions (Inline Queries and Deep Links)

Illustrates how `src/telegram_bot/__main__.py` interacts with the Telegram Bot API via long polling to support **PvP Challenge** creation, deep-link launching, and score sharing.

```mermaid
sequenceDiagram
    autonumber
    participant User as Telegram User
    participant TG as Telegram Bot API
    participant Bot as Telegram Bot (__main__.py)
    participant WebApp as Web UI / Mini App

    rect rgb(245, 240, 255)
        Note over TG,Bot: Bot Startup (post_init)
        Bot->>TG: set_my_commands([/start, /help])
        Bot->>TG: run_polling(allowed_updates=ALL_TYPES)
    end

    opt Inline Query: New PvP Challenge or Share Score
        User->>TG: Type @botname (empty) OR @botname score <value> <seed>
        TG->>Bot: InlineQuery update
        alt query starts with "score" and has >= 3 parts
            Bot->>Bot: Build InlineQueryResultArticle with deep_link = https://t.me/<bot>?start=<seed>
        else Default new PvP Challenge
            Bot->>Bot: Generate 8-char UUID seed
            Bot->>Bot: Build 3 cards (en, de, ru) with https://t.me/<bot>?start=<seed>_<lang>
        end
        Bot->>TG: answer(results, cache_time=0)
        TG-->>User: Show inline cards to post in chat
    end

    opt Deep Link or Direct /start Command
        User->>TG: /start OR /start <seed>_<lang> (from Challenge button)
        TG->>Bot: CommandHandler("start") update
        alt Deep link argument present (<seed>_<lang> or <seed>, len(seed) < 20)
            Bot->>Bot: Append ?seed=<seed>&lang=<lang> (or ?seed=<seed>) to GAME_URL
        else Plain /start
            Bot->>Bot: Use base GAME_URL
        end
        Bot->>TG: reply_text(msg, InlineKeyboardButton(web_app=WebAppInfo(url=current_game_url)))
        TG-->>User: Render "Play Word Game" launcher button
        User->>WebApp: Tap launcher button (opens Mini App with query params)
    end
```

## 6. Observability and Health Probes

Illustrates Prometheus metrics scraping against the **Game API** and health probes on both services. `make deploy` waits for both probes.

```mermaid
sequenceDiagram
    autonumber
    participant Prom as Prometheus (15s scrape)
    participant Docker as Docker Healthcheck (30s)
    participant GameAPI as Game API (:8080)
    participant EmbAPI as Embedding Service (:8000)

    rect rgb(255, 248, 235)
        Note over Prom,GameAPI: Prometheus Metrics Scrape
        Prom->>GameAPI: GET /metrics (Authorization: Basic prom_user:<password>)
        GameAPI->>GameAPI: verify_metrics_auth() via secrets.compare_digest
        alt Valid credentials
            GameAPI-->>Prom: 200 OK text/plain (prometheus_client.generate_latest())
        else Invalid credentials
            GameAPI-->>Prom: 401 Unauthorized (WWW-Authenticate: Basic)
        end
    end

    rect rgb(235, 250, 245)
        Note over Docker,EmbAPI: Embedding Service Docker HEALTHCHECK
        Docker->>EmbAPI: GET /health
        EmbAPI->>EmbAPI: get_model() + await asyncio.to_thread(model.encode, ["test"])
        alt Model loaded and responsive
            EmbAPI-->>Docker: 200 OK {"status": "healthy", "model": "loaded", "version": "v2026.12.28"}
        else Model missing or encode error
            EmbAPI-->>Docker: 503 Service Unavailable
        end
    end

    rect rgb(245, 245, 250)
        Note over Docker,GameAPI: Game API Docker HEALTHCHECK (same request as an operator check)
        Docker->>GameAPI: GET /api/health
        GameAPI-->>Docker: 200 OK {"status": "ok", "version": "v2026.12.28"}
    end
```

## 7. Offline Embedding Model Evaluation

Illustrates one run of `scripts/evaluate_embeddings.py`. The first evaluated model is always the baseline from the `embeddings` config section.

```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator
    participant CLI as evaluate_embeddings.py
    participant Data as dataset.py
    participant Enc as build_sentence_transformer_encoder
    participant KPI as kpis.py
    participant Cmp as compare.py
    participant Rep as report.py

    Op->>CLI: make evaluate-embeddings
    CLI->>CLI: load_config(), parse_settings(), select_models()
    loop For each configured language
        CLI->>Data: load_dataset(path, language)
        Data-->>CLI: Validated rows and SHA-256
        CLI->>CLI: Warn about targets missing from the Dictionary
        CLI->>Data: build_boards(dataset, seed)
        Data-->>CLI: 4 other Target Words per close and related row
    end
    loop For the baseline, then each candidate
        CLI->>Enc: (model_path, dimension)
        Enc-->>CLI: encode function (CPU, local_files_only=True)
        CLI->>CLI: Encode unique texts in batches, check every vector
        CLI->>CLI: Warm up, then time single guesses
        CLI->>KPI: compute_kpis(), macro_kpis(), suggest_threshold(), lost_comparisons()
        KPI-->>CLI: Per-language and macro results
        CLI->>Cmp: check_floors(macro, kpi_floors)
        CLI->>CLI: Release the model
    end
    loop For each candidate
        CLI->>Cmp: compare_models(baseline, candidate, seed, samples)
        Cmp-->>CLI: Differences with 95% intervals and a verdict
    end
    alt Invalid input or model failure at any step above
        CLI-->>Op: Exit code 2, no report
    else Completed
        CLI->>Rep: write_report(report, output_dir)
        Rep-->>CLI: JSON and Markdown paths
        CLI-->>Op: Exit code 0, or 1 with --fail-on-regression after a regression or missed floor
    end
```

## 8. Live Duel: Create, Join, and Synchronized Start

Illustrates how two players reach the same start. No **Target Word** is sent before both boards are dealt.

```mermaid
sequenceDiagram
    autonumber
    participant A as Creator (duel.js)
    participant API as Game API (api.py, duel_socket.py)
    participant DM as DuelManager
    participant D as Duel (supervisor task)
    participant B as Opponent (duel.js)

    A->>API: POST /api/duel?lang=en
    API->>DM: create(lang)
    DM->>D: Duel(secret Seed, first seat taken)
    API-->>A: duel_id, player_token
    A->>A: Store token, show /?duel=<duel_id>
    A->>API: WS /api/duel/{duel_id}/ws, then hello with token
    API->>D: connect(token, connection)
    D-->>A: state (waiting)

    B->>API: GET /api/duel/{duel_id}
    API-->>B: status, lang, joinable (no seat taken)
    B->>API: POST /api/duel/{duel_id}/join
    API->>D: join()
    alt Second seat already taken or duel not waiting
        API-->>B: 409 Conflict
    else Seat free
        API-->>B: player_token
        D-->>A: state (opponent joined)
        B->>API: WS /api/duel/{duel_id}/ws, then hello with token
        API->>D: connect(token, connection)
        D-->>A: state (countdown)
        D-->>B: state (countdown)
        D->>D: Countdown over: init_game(seed) for both seats without awaiting
        D-->>A: state (active, 5 Target Words)
        D-->>B: state (active, same 5 Target Words)
    end
```

## 9. Live Duel: Guess with Opponent Update

Illustrates one **Guess**. The similarity request itself is the same as in [Play Round](#3-play-round-and-store-first-similarity-resolution).

```mermaid
sequenceDiagram
    autonumber
    participant A as Player A (duel.js)
    participant S as duel_socket.py (A's connection)
    participant D as Duel
    participant WG as WordGame (A's seat)
    participant Emb as Embedding Service
    participant B as Player B (duel.js)

    A->>S: guess (id 7, word)
    S->>D: handle(command)
    D->>D: Take the lock of A's seat
    alt A is finished or the duel is not active
        D-->>A: error (reply_to 7, not_active)
    else A is knocked out
        D-->>A: error (reply_to 7, knocked_out), nothing changed
    else A is playing
        D->>WG: await play_round(word, blocked_ids as of now)
        WG->>Emb: POST /v1/get_similarity
        Note over D,B: B's commands go on meanwhile
        alt Embedding Service fails
            D-->>A: error (reply_to 7, internal_error), nothing changed
        else Word too similar
            D-->>A: error (reply_to 7, too_similar), nothing changed
        else Only the blocked word matches
            D-->>A: error (reply_to 7, word_blocked), nothing changed
        else A finished or the duel ended while scoring
            D-->>A: error (reply_to 7, not_active), frozen score stands
        else Scored
            Emb-->>WG: similarity_score[]
            WG-->>D: GameState
            D->>D: Add a Perk Credit for each cleared Gold Word
            D-->>A: state (reply_to 7, own board and round details)
            D-->>B: state (A's score, Lives and time, no words)
            D->>D: Wake the supervisor, because Bonus Time moved the deadline
        end
    end
```

## 10. Live Duel: Disconnect and Reconnect

Illustrates a lost connection during play. A player who has already finished has no grace period, because their score stands.

```mermaid
sequenceDiagram
    autonumber
    participant A as Player A (duel.js)
    participant S as duel_socket.py
    participant D as Duel (supervisor task)
    participant B as Player B (duel.js)

    A--xS: Connection lost (closed, or WebSocket ping failed)
    S->>D: disconnect()
    D->>D: Start grace period, A's clock keeps running
    D-->>B: state (opponent disconnected)
    alt A returns in time
        A->>S: WS /api/duel/{duel_id}/ws, then hello with stored token
        S->>D: connect(token, connection)
        D->>D: Clear grace period, close an older connection with 4409
        D-->>A: state (complete view, no replay needed)
        D-->>B: state (opponent connected)
    else A's clock runs out first
        D->>D: Freeze A's score, B plays on
    else Grace period ends
        alt B is connected or finished
            D-->>B: state (result win, forfeit)
        else B is also away and unfinished
            D->>D: Abandoned, no winner
        end
    end
    D->>D: Keep the result for the retention time, then remove the duel
```

## 11. Live Duel: Use a Perk

Illustrates a Knock-Out. Block Word follows the same path. Extra Time has no opponent check and no end, because it only moves A's own clock. Message fields are in [Perks](api-and-data.md#perks).

```mermaid
sequenceDiagram
    autonumber
    participant A as Player A (duel.js)
    participant D as Duel (duel.py)
    participant P as PlayerPerks (perks.py)
    participant B as Player B (duel.js)

    A->>D: perk (id 3, knock_out)
    D->>D: Take the lock of A's seat only
    alt A is not playing or is knocked out
        D-->>A: error (reply_to 3, not_active or knocked_out)
    else A may act
        D->>P: A.use(knock_out, B, now), B is None if offline or finished
        alt B cannot be hit, or A cannot pay
            P-->>D: PerkUnavailableError or ValueError
            D-->>A: error (reply_to 3, perk_unavailable or not_enough_score), nothing charged
        else Allowed
            P->>P: Take a Perk Credit or points, start the effect on B, without awaiting
            P-->>D: credit or points
            D->>D: game_perks_total.inc(), wake the supervisor for the new deadline
            D-->>A: state (reply_to 3, perk_event by you)
            D-->>B: state (knocked_out_seconds, perk_event by opponent)
            opt B submits during the Knock-Out
                B->>D: guess (id 9)
                D-->>B: error (reply_to 9, knocked_out), the text is kept
            end
            D->>P: Supervisor: end_due_effects(now)
            D-->>B: state (no longer knocked out)
            D-->>A: state
        end
    end
```
