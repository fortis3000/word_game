# Business Process Diagrams (BPMN)

This document is the Single Source of Truth (SSOT) for end-to-end business workflows in the **Word Similarity Game**. Workflows use BPMN 2.0 semantics mapped onto Mermaid `flowchart` swimlane diagrams (`subgraph` pools/lanes). For canonical terminology see [`GLOSSARY.md`](../../GLOSSARY.md); for message-level HTTP/method call sequences see [Call Diagrams](call-diagrams.md).

## BPMN-to-Mermaid Notation Legend

| BPMN 2.0 Concept | Mermaid Representation | Example |
| --- | --- | --- |
| Pool / Swimlane | `subgraph PoolName["Pool / Actor"]` | `subgraph Player["Player and Web UI"]` |
| Start Event | Circle `(( ))` | `s(("Start: Open Game"))` |
| End Event | Double Circle `((( )))` | `e((("End: Game Over")))` |
| Task / Activity | Rounded Box `( )` or Rectangle `[ ]` | `t["Process Guess"]` |
| Exclusive Gateway (XOR) | Diamond `{ }` | `g{"Matches >= 1?"}` |
| Sequence Flow (same pool) | Solid Arrow `-->` | `a --> b` |
| Message Flow (cross-pool) | Dashed Arrow `-.->` | `ui -.-> api` |

## Process 1: Solo Gameplay Lifecycle

Covers language selection, seeded **Deck** initialization, iterative **Guess** evaluation, optional actions (**Shuffle**, **How to Play** pause/resume, manual Quit), and Game Over termination gates.

```mermaid
flowchart TD
    subgraph UI["Pool: Player and Web UI (src/game/static/js/app.js)"]
        U_START(("Start: Open Web UI"))
        U_LANG["Select Language (en, de, ru) and Click Start"]
        U_COUNT["Run 3-Second Countdown Overlay"]
        U_PLAY["Display 5 Target Words, 5 Lives, 120s Timer"]
        U_ACTION{"Player Action?"}
        U_INPUT["Type Guess and Check isValidInput()"]
        U_VALID{"Valid Input?\n(>2 letters and >=2 unique)"}
        U_ERR["Shake Input Box (Client/400 Error)"]
        U_SHUF_CHK{"Score >= 200?"}
        U_HELP["Open How to Play Screen (Pause UI Timer)"]
        U_HELP_CLOSE["Close How to Play (Resume UI Timer)"]
        U_QUIT["Click Quit Button"]
        U_UPDATE["Update Board, Score, Lives, Timer"]
        U_OVER{"game_over == true?"}
        U_GAMEOVER((("End: Game Over Screen")))
        U_SUMMARY((("End: Summary Screen\n(Total Score and Words Found)")))
    end

    subgraph API["Pool: Game API (src/game/api.py and main.py)"]
        A_START["POST /api/game/start\nInit Seeded Deck (5 Target Words, 5 Lives, 120s)"]
        A_PLAY["POST /api/game/{session_id}/play\nTrim and Lowercase Guess"]
        A_TIME{"time_remaining > 0?"}
        A_SCORE_GATE{"Any Score > 0.98?"}
        A_REJECT["Raise ValueError -> HTTP 400\n(Too Similar / On Screen)"]
        A_MATCH_GATE{"Matches >= 0.6?\n(Clear up to 3 Words)"}
        A_CLEAR["Add round_score += int(score * 100)\nAdd +2s Bonus Time per Cleared Word\nRefill Target Words from Deck"]
        A_MISS["Decrement Lives by 1"]
        A_END_GATE["Evaluate is_game_over()\nlives <= 0 OR time <= 0\nOR (deck empty AND board empty)"]
        A_SHUF["POST /api/game/{session_id}/shuffle\nDeduct 200 pts, Discard Board, Refill Deck"]
        A_PAUSE["POST /api/game/{session_id}/pause"]
        A_RESUME["POST /api/game/{session_id}/resume"]
        A_STOP["POST /api/game/{session_id}/stop\nCompute Summary and Delete Session"]
    end

    subgraph EMB["Pool: Embedding Service (src/embedding_service/main.py)"]
        E_SIM["POST /v1/get_similarity\nResolve Pre-Calculated Store First\nEncode Unique Misses -> Cosine Dot Product"]
    end

    U_START --> U_LANG --> U_COUNT
    U_COUNT -.->|"POST /api/game/start"| A_START
    A_START -.->|"StartGameResponse"| U_PLAY
    U_PLAY --> U_ACTION

    U_ACTION -->|"Submit Guess"| U_INPUT --> U_VALID
    U_VALID -->|"No"| U_ERR --> U_ACTION
    U_VALID -->|"Yes"| A_PLAY

    A_PLAY -.->|"POST /v1/get_similarity"| E_SIM
    E_SIM -.->|"similarity_score[]"| A_TIME
    A_TIME -->|"No (Expired)"| A_END_GATE
    A_TIME -->|"Yes"| A_SCORE_GATE
    A_SCORE_GATE -->|"Yes"| A_REJECT
    A_REJECT -.->|"HTTP 400"| U_ERR
    A_SCORE_GATE -->|"No"| A_MATCH_GATE
    A_MATCH_GATE -->|"Yes (1..3 words)"| A_CLEAR --> A_END_GATE
    A_MATCH_GATE -->|"No (0 words)"| A_MISS --> A_END_GATE
    A_END_GATE -.->|"GameState"| U_UPDATE
    U_UPDATE --> U_OVER
    U_OVER -->|"No"| U_ACTION
    U_OVER -->|"Yes"| U_GAMEOVER

    U_ACTION -->|"Shuffle"| U_SHUF_CHK
    U_SHUF_CHK -->|"No (Disabled)"| U_ACTION
    U_SHUF_CHK -->|"Yes"| A_SHUF
    A_SHUF -.->|"GameState"| U_UPDATE

    U_ACTION -->|"How to Play"| U_HELP
    U_HELP -.->|"POST /pause"| A_PAUSE
    U_HELP --> U_HELP_CLOSE
    U_HELP_CLOSE -.->|"POST /resume"| A_RESUME
    U_HELP_CLOSE --> U_ACTION

    U_ACTION -->|"Quit"| U_QUIT
    U_QUIT -.->|"POST /stop"| A_STOP
    A_STOP -.->|"Summary JSON"| U_SUMMARY
```

## Process 2: PvP Challenge and Score Sharing

Covers generating a seeded **PvP Challenge** via Telegram inline queries, joining via deep link into an identical **Deck** draw, and sharing the final score back into Telegram chats.

```mermaid
flowchart TD
    subgraph Challenger["Pool: Challenger (Telegram Client)"]
        C_START(("Start: Type @botname in Chat"))
        C_PICK["Select Language Card (en, de, or ru)"]
        C_SEND["Send PvP Challenge Message with Accept Button"]
    end

    subgraph Bot["Pool: Telegram Bot (src/telegram_bot/__main__.py)"]
        B_INLINE["Handle InlineQueryHandler\nGenerate 8-Char UUID Seed\nBuild en, de, ru Deep Links\nhttps://t.me/<bot>?start=<seed>_<lang>"]
        B_START["Handle /start <seed>_<lang>\nBuild WebAppInfo URL\nGAME_URL?seed=<seed>&lang=<lang>"]
        B_SCORE_INLINE["Handle InlineQuery 'score <score> <seed>'\nBuild Scorecard with Deep Link\nhttps://t.me/<bot>?start=<seed>"]
    end

    subgraph Opponent["Pool: Opponent (Telegram Client and Web App)"]
        O_CLICK["Tap Accept Challenge Deep Link"]
        O_LAUNCH["Tap Play Word Game WebApp Button"]
        O_AUTO["DOMContentLoaded Detects ?lang= in URL\nAuto-Selects Language and Triggers Countdown"]
        O_PLAY["Play Seeded Game Session\n(POST /api/game/start?lang=<lang>&seed=<seed>)"]
        O_DONE["Reach Game Over or Summary Screen"]
        O_SHARE_BTN["Click Share Score Button"]
        O_ENV{"Native Telegram WebApp?\n(initData present, not web/weba/webk,\nswitchInlineQuery supported)"}
        O_SWITCH["Call Telegram.WebApp.switchInlineQuery\n('score <score> <seed>')"]
        O_TOAST["Show Warning Toast\n(Available only in Telegram)"]
        O_END_WEB((("End: Local Share Blocked")))
        O_END_TG((("End: Scorecard Shared in Chat")))
    end

    subgraph GameAPI["Pool: Game API (src/game/api.py and main.py)"]
        G_SEED["WordManager.init_game(seed)\nrandom.Random(seed).shuffle(sorted(all_ids))\nDeals Identical Target Words and Refills"]
    end

    C_START -.->|"Inline Query"| B_INLINE
    B_INLINE -.->|"3 Language Challenge Cards"| C_PICK --> C_SEND
    C_SEND -.->|"Chat Message"| O_CLICK
    O_CLICK -.->|"/start <seed>_<lang>"| B_START
    B_START -.->|"WebApp Launcher Button"| O_LAUNCH --> O_AUTO
    O_AUTO -.->|"POST /api/game/start?lang=&seed="| G_SEED
    G_SEED -.->|"Identical Seeded Deck"| O_PLAY --> O_DONE --> O_SHARE_BTN --> O_ENV
    O_ENV -->|"No (Browser or Telegram Web)"| O_TOAST --> O_END_WEB
    O_ENV -->|"Yes (Native Telegram)"| O_SWITCH
    O_SWITCH -.->|"Inline Query 'score <score> <seed>'"| B_SCORE_INLINE
    B_SCORE_INLINE -.->|"Scorecard Result"| O_END_TG
```

## Process 3: Offline Dictionary and Pre-Calculated Embeddings Lifecycle

Covers updating language **Dictionaries**, generating paired **Pre-Calculated Embeddings** (`<lang>.meta.json` and `<lang>.f32`), and **Embedding Service** startup validation and fallback gateways. The artifacts are generated on a development machine and copied to the server, so that PyTorch is not installed on the server a second time.

```mermaid
flowchart TD
    subgraph Ops["Pool: Operator and Offline Pipeline (Development Machine)"]
        P_START(("Start: Dictionary Update or Release"))
        P_CSV["Update or Extract Dictionary CSV\n(scripts/extract_top2000.py or data/dicts/*.csv)"]
        P_CLI["Run scripts/precompute_embeddings.py\n(or make precompute-embeddings)"]
        P_HASH["Compute Source CSV dict_sha256\nCheck Existing Artifact Metadata"]
        P_FRESH{"Up to Date AND\nNOT --force?"}
        P_SKIP["Skip Language (Log 'skipped')"]
        P_ENCODE["Deduplicate Exact Words\nLazy-Load SentenceTransformer (CPU float32)\nEncode in Batches (--batch-size 64)"]
        P_SAVE["Atomically Save Paired Artifacts\nWrite Temp + fsync + Path.replace()\n<lang>.f32 and <lang>.meta.json"]
        P_DONE["Precomputation Complete"]
        P_COPY["Copy Artifacts to the Server\nRestart Embedding Service"]
    end

    subgraph EmbStart["Pool: Embedding Service Startup (src/embedding_service/main.py)"]
        S_BOOT["Lifespan Startup:\nload_model() -> load_configured_embeddings()"]
        S_LOOP["For Each Configured Language in configs/config.yaml"]
        S_EXISTS{"Both .meta.json and\n.f32 Exist?"}
        S_VALID{"Valid JSON, Schema, Model,\nDim, Byte Length, Unit Norms?"}
        S_CORRUPT((("End: Fail-Fast RuntimeError\n(Corrupt or Mismatched Artifact)")))
        S_SHA{"dict_sha256 Matches\nSource CSV?"}
        S_REQ_MISS{"REQUIRE_PRECOMPUTED_EMBEDDINGS\n== true?"}
        S_REQ_STALE{"REQUIRE_PRECOMPUTED_EMBEDDINGS\n== true?"}
        S_FAIL_REQ((("End: Fail-Fast RuntimeError\n(Missing or Stale Under Strict Mode)")))
        S_WARN_MISS["Log Structured JSON Warning\nSkip Language (Live Model Fallback)"]
        S_WARN_STALE["Log Structured JSON Warning\nKeep Valid Vectors + Fallback for Unseen Words"]
        S_LOAD["Merge into Immutable EmbeddingStore\nBuild Write-Protected float32 NumPy Matrix"]
        S_READY((("End: Service Ready (Serving Requests)")))
    end

    P_START --> P_CSV --> P_CLI --> P_HASH --> P_FRESH
    P_FRESH -->|"Yes"| P_SKIP --> P_DONE
    P_FRESH -->|"No"| P_ENCODE --> P_SAVE --> P_DONE

    P_DONE --> P_COPY
    P_COPY -.->|"Artifacts Mounted at EMBEDDINGS_PATH"| S_BOOT
    S_BOOT --> S_LOOP --> S_EXISTS
    S_EXISTS -->|"Neither File Exists"| S_REQ_MISS
    S_REQ_MISS -->|"Yes"| S_FAIL_REQ
    S_REQ_MISS -->|"No"| S_WARN_MISS --> S_LOAD
    S_EXISTS -->|"One or Both Exist"| S_VALID
    S_VALID -->|"No (Incomplete/Corrupt/Mismatch)"| S_CORRUPT
    S_VALID -->|"Yes"| S_SHA
    S_SHA -->|"Match"| S_LOAD
    S_SHA -->|"Mismatch (Stale)"| S_REQ_STALE
    S_REQ_STALE -->|"Yes"| S_FAIL_REQ
    S_REQ_STALE -->|"No"| S_WARN_STALE --> S_LOAD
    S_LOAD --> S_READY
```

## Process 4: Embedding Model Evaluation and Selection

Covers comparing candidate models with the configured one, from candidate to report, human decision and rollout. The tool only advises: every change after the report is made by a person. KPI and verdict definitions are in [API, Data & Metrics Reference](api-and-data.md#evaluation-kpis); commands are in the [runbook](../operations/development-and-deployment.md#evaluating-embedding-models).

```mermaid
flowchart TD
    subgraph Operator["Pool: Operator"]
        O_START(("Start: Candidate Model Proposed"))
        O_PREP["Accept License, Download Weights\nAdd Candidate to configs/config.yaml"]
        O_RUN["Run make evaluate-embeddings"]
        O_FIX["Fix Input or Model Files"]
        O_READ["Read Report: Verdict, KPIs,\nWorst-Scored Rows, Runtime Cost"]
        O_LABELS{"Wrong Labels\nFound?"}
        O_RELABEL["Correct Embedding Benchmark\nin a Reviewed Pull Request"]
        O_DECIDE{"Switch Model?"}
        O_KEEP((("End: Keep Current Model")))
        O_THRESHOLD["Review Match Threshold\nAgainst the Suggested Threshold"]
        O_ROLLOUT["Update Model Config and Weights\nRecompute Pre-Calculated Embeddings"]
        O_DONE((("End: New Model Deployed")))
    end

    subgraph Tool["Pool: Offline Evaluation (scripts/evaluate_embeddings.py)"]
        T_CHECK{"Config and\nBenchmark Valid?"}
        T_BOARDS["Draw Seeded Boards\n(Same for Every Model)"]
        T_MODEL["Load Next Model, Encode Words\nCompute KPIs, Release Model"]
        T_VECTORS{"Loaded and\nVectors Valid?"}
        T_MORE{"More Models?"}
        T_COMPARE["Compare Candidates with Baseline\nCheck KPI Floors"]
        T_REPORT["Write JSON and Markdown Report"]
        T_FAIL["Exit Code 2, No Report"]
    end

    O_START --> O_PREP --> O_RUN
    O_RUN -.-> T_CHECK
    T_CHECK -->|"No"| T_FAIL
    T_CHECK -->|"Yes"| T_BOARDS --> T_MODEL --> T_VECTORS
    T_VECTORS -->|"No"| T_FAIL
    T_VECTORS -->|"Yes"| T_MORE
    T_MORE -->|"Yes"| T_MODEL
    T_MORE -->|"No"| T_COMPARE --> T_REPORT
    T_FAIL -.->|"File, Line or Model in Log"| O_FIX --> O_RUN
    T_REPORT -.->|"Report"| O_READ --> O_LABELS
    O_LABELS -->|"Yes"| O_RELABEL --> O_RUN
    O_LABELS -->|"No"| O_DECIDE
    O_DECIDE -->|"No"| O_KEEP
    O_DECIDE -->|"Yes"| O_THRESHOLD --> O_ROLLOUT --> O_DONE
```

## Process 5: Live Duel

Covers inviting, joining, synchronized play, **Perks**, lost connections, and the result of a **Live Duel**. The server decides every transition. Messages and limits are in [API, Data & Metrics Reference](api-and-data.md#live-duels).

```mermaid
flowchart TD
    subgraph Creator["Pool: Creator (Web UI, duel.js)"]
        C_START(("Start: Choose Language\nand Live Duel"))
        C_WAIT["Waiting Screen\nShare or Copy Invite Link"]
        C_PLAY["Play Own Board\nWatch Opponent Progress"]
        C_RESULT((("End: Result Screen")))
    end

    subgraph Opponent["Pool: Opponent (Web UI, duel.js)"]
        O_OPEN(("Start: Open Invite Link"))
        O_CHECK{"Joinable?"}
        O_REFUSED((("End: Duel Full or Ended")))
        O_JOIN["Press Join"]
        O_PLAY["Play Own Board\nWatch Opponent Progress"]
        O_RESULT((("End: Result Screen")))
    end

    subgraph Server["Pool: Game API (src/game/duel.py)"]
        S_CREATE["Create Duel with Secret Seed\nCreator Takes First Seat"]
        S_READY{"Both Connected Before\nInvitation Ends?"}
        S_NONE["No Winner\n(expired or cancelled)"]
        S_COUNT["Run Countdown"]
        S_LEFT_EARLY{"Player Leaves?"}
        S_DEAL["Deal Both Boards and\nStart Both Clocks in One Step"]
        S_EVENT{"What Happens Next?"}
        S_ROUND["Apply Existing Rules to Own Board\nPush Progress to Opponent"]
        S_GOLD{"Guess Cleared\na Gold Word?"}
        S_CREDIT["Add One Perk Credit"]
        S_PERK{"Can Hit the Opponent\nand Can Be Paid?"}
        S_PERK_NO["Refuse with a Reason\nNothing Is Charged"]
        S_PERK_USE["Take a Perk Credit, Else Points\nStart Effect or Add Time in One Step\nTell Both Players"]
        S_PERK_END["Effect Is Over: Tell Both Players\nSame Effect Can Hit Again After Recovery"]
        S_HELD["Refuse with a Reason\nBoard, Score and Lives Unchanged"]
        S_FREEZE["Player Finished: Freeze Score"]
        S_BOTH{"Both Finished?"}
        S_GRACE{"Back Within\nGrace Period?"}
        S_OTHER{"Opponent Also Away\nand Unfinished?"}
        S_FORFEIT["Opponent Wins by Forfeit"]
        S_ABANDON["Abandoned, No Winner"]
        S_COMPARE["Higher Score Wins, Equal Is a Draw"]
        S_SEND["Send Same Result to Both\nRemove Duel Later"]
    end

    C_START -.->|"POST /api/duel"| S_CREATE
    S_CREATE -.->|"duel_id and token"| C_WAIT
    C_WAIT -.->|"Link in Any Chat"| O_OPEN
    O_OPEN --> O_CHECK
    O_CHECK -->|"No"| O_REFUSED
    O_CHECK -->|"Yes"| O_JOIN
    O_JOIN -.->|"POST /join, then WebSocket"| S_READY
    C_WAIT -.->|"WebSocket"| S_READY
    S_READY -->|"No, or a Player Leaves"| S_NONE --> S_SEND
    S_READY -->|"Yes"| S_COUNT --> S_LEFT_EARLY
    S_LEFT_EARLY -->|"Yes"| S_NONE
    S_LEFT_EARLY -->|"No"| S_DEAL --> S_EVENT
    S_DEAL -.->|"Same 5 Target Words"| C_PLAY
    S_DEAL -.->|"Same 5 Target Words"| O_PLAY
    C_PLAY -.->|"Guess, Shuffle or Perk"| S_EVENT
    O_PLAY -.->|"Guess, Shuffle or Perk"| S_EVENT
    S_EVENT -->|"Guess or Shuffle"| S_ROUND --> S_GOLD
    S_GOLD -->|"Yes"| S_CREDIT --> S_EVENT
    S_GOLD -->|"No"| S_EVENT
    S_EVENT -->|"Command While Knocked Out, or Guess\nMatching Only the Blocked Word"| S_HELD --> S_EVENT
    S_EVENT -->|"Perk"| S_PERK
    S_PERK -->|"No"| S_PERK_NO --> S_EVENT
    S_PERK -->|"Yes"| S_PERK_USE --> S_EVENT
    S_EVENT -->|"Effect Time Is Up"| S_PERK_END --> S_EVENT
    S_EVENT -->|"No Lives, Time or Words Left"| S_FREEZE --> S_BOTH
    S_BOTH -->|"No"| S_EVENT
    S_BOTH -->|"Yes"| S_COMPARE --> S_SEND
    S_EVENT -->|"Unfinished Player Leaves"| S_FORFEIT --> S_SEND
    S_EVENT -->|"Unfinished Player Disconnects"| S_GRACE
    S_GRACE -->|"Yes"| S_EVENT
    S_GRACE -->|"Clock Ran Out First"| S_FREEZE
    S_GRACE -->|"No"| S_OTHER
    S_OTHER -->|"No"| S_FORFEIT
    S_OTHER -->|"Yes"| S_ABANDON --> S_SEND
    S_SEND -.->|"result"| C_RESULT
    S_SEND -.->|"result"| O_RESULT
```

## Process 6: Release, Deployment and Rollback

Covers the way from a merged pull request to a version on the server, and back to an older one. A person starts both the **Release** and the **Deployment**. Commands are in the [runbook](../operations/development-and-deployment.md#releasing-and-deploying).

```mermaid
flowchart TD
    subgraph Operator["Pool: Operator"]
        O_START(("Start: Pull Request Merged"))
        O_RELEASE["Start the Release Workflow on master"]
        O_WAIT["Read the Reason in the Workflow Log"]
        O_NOTES["Check the Release Notes"]
        O_CHECKOUT["On the Server: Fetch and\nCheck Out the Release Tag"]
        O_FIX["Fix the Cause"]
        O_VERIFY{"Health Shows the Version\nand the Game Works?"}
        O_PICK["Pick an Older ok Version\nin deployments.log"]
        O_DONE((("End: Version Is Live")))
    end

    subgraph GitHub["Pool: GitHub (Actions and Releases)"]
        G_TEST["Run CI and Extended tests on master"]
        G_GATE{"On master, Both Passed,\nNot Yet Released?"}
        G_STOP["Stop, Create Nothing"]
        G_PUBLISH["Choose Version from UTC Date\nCreate Tag and Release with Notes"]
    end

    subgraph Server["Pool: Server (make deploy)"]
        S_VERSION{"Git Provides\na Version?"}
        S_BUILD{"Images Built\nwith the Version?"}
        S_ABORT["Stop, Record Nothing\nRunning Services Unchanged"]
        S_UP{"Stack Started\nand Healthy?"}
        S_OK["Record ok, Then Clean Up"]
        S_FAILED["Record failed\nExit with Error"]
    end

    O_START -.-> G_TEST
    O_START --> O_RELEASE
    O_RELEASE -.-> G_GATE
    G_TEST -->|"Results"| G_GATE
    G_GATE -->|"No"| G_STOP
    G_STOP -.-> O_WAIT --> O_RELEASE
    G_GATE -->|"Yes"| G_PUBLISH
    G_PUBLISH -.->|"vYYYY.MM.DD"| O_NOTES --> O_CHECKOUT
    O_CHECKOUT -.->|"make deploy"| S_VERSION
    S_VERSION -->|"No"| S_ABORT
    S_VERSION -->|"Yes"| S_BUILD
    S_BUILD -->|"No"| S_ABORT
    S_ABORT -.-> O_FIX --> O_CHECKOUT
    S_BUILD -->|"Yes"| S_UP
    S_UP -->|"Yes"| S_OK
    S_UP -->|"No"| S_FAILED
    S_OK -.-> O_VERIFY
    S_FAILED -.-> O_PICK
    O_VERIFY -->|"Yes"| O_DONE
    O_VERIFY -->|"No"| O_PICK
    O_PICK -->|"Rollback"| O_CHECKOUT
```
