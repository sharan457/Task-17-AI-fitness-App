AI Fitness Assistant

A retrieval-augmented workout assistant with:
- Exercise RAG over Weaviate (hybrid search)
- User memory (optional) stored in Weaviate
- Support FAQ bot backed by a `SupportFAQ` collection
- LLM router that intelligently delegates each user query to SupportFAQ, Workout RAG, or both

Requirements
- Python 3.12+
- Weaviate Cloud instance and API key
- OpenAI API key

Environment Variables
Create a `.env` next to `main.py` (or at project root). Values are read at startup.

```
WEAVIATE_CLUSTER_URL=...       # e.g. https://your-cluster.weaviate.cloud
WEAVIATE_API_KEY=...
OPENAI_API_KEY=...
# Optional
OPENAI_MODEL=gpt-4o-mini
```

Data
- Exercise CSV: `Data/DB files/Exercise Database Mapping - main.csv`
- Support text: `Data/Rag support/support.txt`

Install
Use your existing environment or create a new one and install deps:

```bash
pip install -r requirements.txt
```

CLI Usage
Run from `ai-fitness-assistant/`:

```bash
python main.py [ACTION]
```

Actions are mutually exclusive; each performs only its task:
- --start-chat
  - Starts the interactive chat only.
- --ensure-collection
  - Ensures the `Exercise` collection exists (creates if missing) and prints current collection names.
- --ingest
  - Ensures collection exists and ingests the exercise CSV only.
- --recreate-collection
  - Recreates the `Exercise` schema only (sets `FORCE_RECREATE_COLLECTION=1` for this run).
- --upload-support
  - Uploads support FAQs from `Data/Rag support/support.txt` into `SupportFAQ` only.

If no action is provided, default behavior is: ensure collection → start chat.

Support FAQ Ingestion
- The support uploader uses an LLM-only normalization step to convert arbitrary text into clean JSON Q/A pairs (no data loss), then inserts into `SupportFAQ`.
- Update `Data/Rag support/support.txt` and run:

```bash
python main.py --upload-support
```

Chat Routing
- Every user message is routed by a lightweight LLM:
  - `support` → answer from SupportFAQ (top match)
  - `workout` → answer via Exercise RAG with Weaviate hybrid
  - `both` → support answer first, then workout suggestion
- No hardcoded keywords; the router uses prompt-based intent signals.

Project Structure (key files)
- `main.py`: CLI entrypoint, Weaviate connection, wiring
- `services/ingestion.py`: Exercise schema and ingestion
- `services/rag.py`: Hybrid search, context building, RetrievalQA construction
- `services/chat.py`: Interactive loop, memory, routing, final response
- `services/support.py`: SupportFAQ schema, LLM normalization, upload, search
- `prompts/`: All prompt text (`prompt.py`, `memory_policy.py`, `router.py`, `support_ingest.py`)

Troubleshooting
- Set `WEAVIATE_*` and `OPENAI_API_KEY` in `.env` before running.
- If `--ingest` fails, check the CSV path and Weaviate permissions.
- If support answers don’t appear, run `--upload-support` first.


