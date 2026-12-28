---
work_item: gh-67
issue_url: https://github.com/fortis3000/word_game/issues/67
artifact: outcome_spec
created_at: "2026-12-28T20:14:31Z"
---

# Outcome Spec: Secrets, Settings and Model Files without Manual Upkeep (`gh-67`)

## Goal & Context

Every machine that runs the game needs a hand-written `.env` and a hand-copied `models/` folder. Nothing records which model files are the right ones, and `.env` mixes two real secrets with settings that could be in Git. This work moves all settings into Git, keeps one small file per secret, and lets one command fetch the exact model version that Git names, in the same way for development and production.

The investigation also found two faults in the current setup (evidence in the [Design Plan](design-plan.md#current-state)):

- **Metrics password**: Prometheus never receives the password from `.env`. It always uses the default from the Compose file, while the **Game API** uses the one from `.env`. So either Prometheus is locked out, or `/metrics` is protected only by a password that is written in this repository.
- **Too much access**: all three services receive every secret, including the Telegram token and the Hugging Face token.

## Desired Outcomes & Invariants

### Settings and Secrets

1. **No `.env`**: No code, script, Compose file or living document reads or requires a `.env` file, and `.env.example` is gone. An old `.env` that is still on a machine has no effect.
2. **Settings are in Git**: Every setting that is not a secret has its value in `docker/docker-compose.yaml` for containers, or as a default in code for local runs. `GAME_URL` can still be overridden from the shell, because a developer's bot needs another address. The unused `DOMAIN_NAME` and the setting `PROMETHEUS_USER` disappear; the user name is fixed as `prom_user`.
3. **One file per secret**: The secrets are `secrets/telegram_bot_token` and `secrets/prometheus_password`. Services read them from this same relative path on a developer's machine and in a container. Git, the Docker build context and `.worktreeinclude` exclude the folder. Neither secret appears in an environment variable, a log or an image.
4. **Each service gets only its own secrets**: The **Telegram Bot** gets the bot token. The **Game API** and Prometheus get the metrics password. The **Embedding Service** gets none.
5. **One command creates them**: `make secrets` asks for the bot token without showing it and generates the metrics password. It creates only what is missing, never prints or overwrites a value, and needs nothing beyond a shell.
6. **No default password**: The **Game API** and Prometheus read the same password file. Without a password, or with an empty one, the **Game API** still runs, but `/metrics` answers `401` to every request.

### Model Files

7. **Git names the exact model**: `embeddings` in `configs/config.yaml` holds `model_name` and a new `revision`, the full commit hash of the model on Hugging Face. The folder follows from both: `models/<organization>--<model>/<revision>/`. No other setting or option can point to model files, so `MODEL_PATH`, `--model-path` and `--baseline-path` disappear. Evaluation candidates also use `revision`, in place of `model_path`.
8. **One command prepares the model**: `make model` downloads the configured model and computes the **Pre-Calculated Embeddings**. If both are already there, it changes nothing and needs neither network nor token.
9. **Only complete downloads count**: An interrupted or failed download is never used, and the next attempt continues or repeats it.
10. **Embeddings belong to one revision**: **Pre-Calculated Embeddings** record the revision they were made with. A different or missing revision is treated like a different model name today: the **Embedding Service** refuses to start with them, and the next preparation computes them again.
11. **The Hugging Face token is not kept**: The project never stores it. The operator types it for the one run that downloads a new model, and only that run can see it. On a developer's machine, the normal Hugging Face login works too.
12. **Services stay offline**: The **Embedding Service** still loads local files only. Only the preparation step contacts Hugging Face.

### Deployment

13. **`make deploy` checks and prepares first**: It checks the secrets before building, and prepares the model after building and before starting anything. If one of these steps fails, the running services are unchanged and `deployments.log` gets no line, as with a failed build today.
14. **Switching the model is a normal Deployment**: Going to a **Release** with another model revision, or back to one, needs no copying by hand. This holds between **Releases** that contain this work. For older ones, see [Human Review](#human-review).
15. **Errors name the fix**: A missing secret, a missing model and a refused download each stop with a message that says which file, command or license page is needed.
16. **Nothing gets heavier**: No new Python packages or services. The server still needs only Git, Make and Docker. The limits of [ADR-0008](../../adr/0008-bounded-disk-usage-on-a-single-server.md) hold, and no script deletes models, secrets or volumes.
17. **The game plays the same**: Routes, ports, rules, scores and the Web UI do not change. Only access to `/metrics` does.

## Scope & Non-Goals

### In Scope

- Secrets, settings and mounts in Compose, and the code that reads them.
- `make secrets`, `make model`, the download script and the two new steps in `make deploy`.
- `revision` in the configuration, the embeddings metadata and the evaluation candidates.
- Tests, living documentation, a migration guide in the runbook and a new ADR, as listed in the [Design Plan](design-plan.md#file-by-file-map).

### Proposed Constitution Updates

To be applied by `execute` once approved at Spec Sign-Off:

- `GLOSSARY.md`: add **Model Revision**: the Hugging Face commit that fixes the exact files of the embedding model, set in `configs/config.yaml`. _Avoid_: model version, checkpoint.
- `CODING_STANDARDS.md`, "Configuration & Secrets": replace the first rule. Settings have their value in Git. Secrets are files in `secrets/`, read only through one helper and granted per service in Compose. Do not add a `.env` file or a default value for a secret.
- `AGENTS.md`: add the download and secrets scripts to the component map, and state that automated **Runs** never read or create files in `secrets/`.
- `docs/adr/`: add ADR-0012 on file-based secrets and pinned model downloads. It also states that ADR-0011's note about copying model files by hand no longer applies.

### Non-Goals

- A secret manager or encrypted secrets in Git. The [comparison](design-plan.md#options-for-secrets) says when that would become worthwhile.
- Putting model files into images, Git LFS or a registry.
- Changing the embedding model, its scores, or the fallback to live encoding when embeddings are missing.
- Versioning the **Dictionaries**, unless question 4 below is answered differently.
- Deleting old model folders automatically.
- Hiding `/metrics` or port `8000` from the public network.
- Editing `.github/workflows/ci.yml`.

## Acceptance & Verification

### Deterministic Checks

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

Also run `make test-embedding`, `make test-e2e` and `make check-images`, because the changes touch `src/embedding_service/`, `src/data/embeddings.py`, `src/game/` and `docker/`.

### Behavioral Test Cases

No test needs Docker, network, model files or real secrets. Docker and the Hugging Face client are replaced at their boundary, and secrets are created in temporary folders.

1. **Compose wiring (1, 2, 3, 4)**: no service uses `env_file`. The secrets of each service are exactly those of invariant 4, mounted at the path the code reads. Neither secret appears under `environment`, and `HF_TOKEN` appears only on the preparation job, without a value. The user name in `configs/prometheus.yml` equals the one in the **Game API**.
2. **Ignored files (3)**: Git reports nothing after `make secrets`. `.dockerignore` lists `secrets/`, and `.worktreeinclude` does not.
3. **Creating secrets (5)**: the first run creates both files, a second run changes neither, and one missing file is added without touching the other. No value appears in the output. An empty answer creates no file. The names in the script equal those in Compose.
4. **Reading secrets (3, 15)**: a trailing newline is removed. A missing or empty file counts as no secret. The **Telegram Bot** then stops with a message that names the file and `make secrets`.
5. **Metrics access (6)**: the right password gets `200`, a wrong one `401`. Without a password, or with an empty one, every request gets `401`, including one with the old default password, and `GET /api/health` still answers `200`.
6. **Model folder (7)**: name and revision give the expected path. A missing or shortened revision, a branch name, or a model name that would leave `models/` is refused with a clear message.
7. **Download (8, 9, 11, 15)**: a present model causes no call to the client. A failed or incomplete download exits with an error and leaves no final folder, and the next attempt succeeds. A refused access names the license page and the token. The token never appears in the output.
8. **Embeddings and revision (10)**: artifacts from another revision, or without one, are recomputed. An unchanged revision is skipped. The **Embedding Service** refuses to start with a wrong revision (`make test-embedding`).
9. **Embedding Service startup (7, 12, 15)**: it loads the folder derived from the configuration with `local_files_only=True`. If the folder is missing, it stops and names `make model`.
10. **Deployment order (13)**: the recorded calls are build, preparation, start, cleanup. A missing secret stops before the build. A failed preparation stops before the start, records nothing and deletes nothing.
11. **Evaluation (7)**: baseline and candidates load from their derived folders. A candidate with `model_path` is refused as an unknown key.
12. **Images (3, 16)**: `make check-images` confirms that the embedding image can start both preparation scripts without network, and that no image contains `/app/secrets` or `/app/models`.

Existing tests that encode the old behavior are updated without loosening them: the list of mounts, the `make deploy` calls, the metrics credentials, the bot token from the environment, and the model path options.

### Human Review

These steps need the server, real secrets or real model files, so they happen outside the **Run**. `execute` MUST list them as outstanding.

1. **Before merge, on a development machine**: run `make model`, start the services, and play one game per language. Compare a few **Similarity Scores** with the live game. They must be the same.
2. **After release, on the server**: follow the migration guide. Then check that:
   - Prometheus shows its target `game-app:8080` as up,
   - the old default password gets `401` on `/metrics`,
   - the bot answers `/start`, and
   - `docker inspect` of the game container shows no token.
3. **Keep the old files for now**: a rollback to a **Release** from before this change still needs `.env` and `models/embeddinggemma300/`. Delete both, and revoke the old Hugging Face token, only when a second **Release** with the new system has worked.

## Open Questions / Assumptions

1. **Which revision of the model is in use today?** (blocking) `execute` needs the full 40-character hash and must not guess it. This Workspace has no model files, and Hugging Face could not be reached from it. One of these commands shows the hash, depending on how the model was downloaded:

   ```bash
   # Cloned with Git
   git --git-dir=models/embeddinggemma300/.git rev-parse HEAD
   # Downloaded with the Hugging Face command line tool
   head -n 1 models/embeddinggemma300/.cache/huggingface/download/config.json.metadata
   # Neither: compare this with the SHA-256 on the file's page on Hugging Face
   shasum -a 256 models/embeddinggemma300/model.safetensors
   ```

   - **Proposed default**: the newest commit of `google/embeddinggemma-300M` whose `model.safetensors` has the same SHA-256 as the file in use. The maintainer supplies the hash at sign-off.
2. **Are plain files the right place for the secrets?** (non-blocking) The alternative with the most to offer is an encrypted file in Git (SOPS with age).
   - **Proposed default**: plain files. There are only two secrets, and both can be recreated in minutes, so encryption and backups would add tools without saving work. The services read files either way, so SOPS can be added later without changing them.
3. **May the server download the model and compute the embeddings itself?** (non-blocking) It needs access to Hugging Face, disk space for a second copy of the model until the old folder is deleted, and enough free memory to load the model a second time for a few minutes. After that, this happens only when the model or a **Dictionary** changes.
   - **Proposed default**: yes. If the server is too small, prepare on a development machine and copy the results as today. `make deploy` then finds them and skips the work.
4. **Should the Dictionaries be added to Git as well?** (non-blocking) They are the last files that must be copied by hand to a new machine. They are small (117 KB in total), but their origin and license are not recorded in the repository.
   - **Proposed default**: no, not in this work. If you confirm that they may be published, `execute` adds the three configured files to Git, and a new machine needs no copied files at all.
5. **Does anything outside this repository read `.env`?** (non-blocking) `DOMAIN_NAME` and `HF_TOKEN` are not used by any code here, so the HTTPS proxy or a private script might use them.
   - **Proposed default**: nothing does. The migration guide repeats this check before `.env` is deleted.
