# ForgeAI: The Agent That Builds Agents

ForgeAI turns a one-paragraph brief plus a folder of documents into a working, tested
retrieval agent. It interviews the requester, checks which topics the documents can
support, generates a declarative agent definition and an eval set, then judges and
optimizes the agent (max 3 iterations) and writes an honest quality report.

> Status: **Step 1 of 11 (foundation)**. Config, LLM layer, schemas and run tracking only.

## Setup (Windows / PowerShell)

1. Install Python 3.11+ and [Ollama](https://ollama.com/download).
2. Pull a small local model:
   ```powershell
   ollama pull qwen2.5:3b
   ```
   (`llama3.2` also works; set `FORGEAI_OLLAMA_MODEL` accordingly.)
3. Create the environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   copy .env.example .env
   ```
4. Verify:
   ```powershell
   .venv\Scripts\python scripts\check_setup.py
   .venv\Scripts\python -m pytest -q
   ```

To use a cloud model instead, set `FORGEAI_LLM_PROVIDER=cloud` plus
`FORGEAI_CLOUD_BASE_URL`, `FORGEAI_CLOUD_API_KEY` and `FORGEAI_CLOUD_MODEL` in `.env`.
Failed cloud calls fall back to Ollama automatically.

## Layout
See `CLAUDE.md` for the architecture, conventions and progress log.
