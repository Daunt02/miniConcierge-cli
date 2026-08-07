# Prompt audit + Gemma 3 4B integration report

## Date

2026-05-28

## Scope

Identify where prompts are referenced/assembled in the repo, especially any mention of:

- prompt/system-role/instruction wrappers
- prompt pack execution
- any Autogen/chat-completion style integration

Then implement “Gemma 3 4B for interactions” in the only discovered LLM execution module.

## Findings: prompt mentions and “prompt assembly”

### 1) Prompt packs exist and are processed as markdown objectives

- Prompt pack manifests: `prompt_packs/**/manifest.json`
- Prompt contents (example):
  - `prompt_packs/v1.0.1/prompts/intro_v1.0.1.md`
  - `prompt_packs/v1.0.1/prompts/alpomega_example.md`
  - `prompt_packs/v1.0.1/prompts/scrape_nominal.md`
  - `prompt_packs/v1.0.1/prompts/scrape_breach.md`

These markdown files contain objective text (e.g., scrape goals, breach trigger keywords) but do **not** include obvious embedded wrapper strings like:

- `system:`
- `role:` / `assistant:`
- `You are ...`
- instruction/preamble blocks

### 2) Worker currently does not assemble chat messages

File inspected: `worker/run_worker.py`

Behavior:

- Loads prompt pack markdown files into `content`.
- Applies keyword-based routing (`BREACH_LIMIT`, `scrape`, `competitor`, etc.).
- Emits deterministic “forensic protocol” outputs.
- Does **not** construct `[{role: "system"|"user"|"assistant", content: ...}]` style message arrays.
- No call path was found from this worker into an LLM invocation.

### 3) Repo-wide prompt wrapper strings were not found in code

Search attempts did not find common wrapper construction patterns in `services/`, `worker/`, and `scripts/`, such as:

- `You are`
- `system:`
- `role:`
- `instruction:`
- `messages =` / `ChatCompletion`
- `autogen`

Conclusion: prompt assembly (chat-style message construction) is missing from the current MVP worker path.

## Findings: where LLM prompting exists

### ALPOmega prompt injection logic exists in `alpomega/__init__.py`

File inspected: `alpomega/__init__.py`

It builds a single text prompt:

- `prompt = f"Context: {json.dumps(context)}\n\n{script}"`

It then runs inference using either:

- HuggingFace `transformers.pipeline("text-generation", ...)`
- an Ollama subprocess fallback `ollama run ...`

However, callsites to `alpomega.execute()` were not discovered in the current worker pipeline.

## Implemented change: Gemma 3 4B

File updated: `alpomega/__init__.py`

### HuggingFace model

- `google/gemma-2b` → `google/gemma-3-4b-it`

### Ollama fallback

- `gemma:2b` → `gemma3:4b`

## Verification

- Ran `python scripts/process_prompt_packs.py v1.0.1`.
- Output indicates both `v1.0.0` and `v1.0.1` packs were processed and results were produced in `results/<version>/`.
- Note: This run exercises the existing deterministic worker flow; it did not confirm that Gemma is being called during worker execution (because there is no discovered call path to `alpomega.execute()` from the worker).

## Next best action

Wire the LLM call into the actual worker execution path:

1. Update `worker/run_worker.py` so that after Sentinel/C0–C4 gate checks pass, it calls `alpomega.execute(...)`.
2. Provide `script_path` content derived from the prompt markdown objective (or from an ALPOmega script generation step).
3. Re-run pack processing to ensure outputs reflect Gemma 3 4B generation.

## Files changed

- `alpomega/__init__.py`
- Added report: `docs/reports/prompt-audit-and-gemma34b-report.md`
