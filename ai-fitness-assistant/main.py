import os
import argparse
from pathlib import Path
from typing import List, Dict, Any
import csv
import weaviate
from weaviate.classes.init import Auth
from services.ingestion import ensure_collection_exists, ingest_csv_rows
from services.chat import chat_loop
from services.support import upload_support_from_file
from services.knowledge import ingest_knowledge_from_path



def load_env_from_dotenv() -> None:
    project_root = Path(__file__).resolve().parent
    for candidate in [project_root / ".env", project_root.parent / ".env"]:
        if candidate.exists():
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        if "=" in line:
                            k, v = line.split("=", 1)
                            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            except Exception:
                pass

load_env_from_dotenv()
WEAVIATE_CLUSTER_URL = os.getenv("WEAVIATE_CLUSTER_URL")
WEAVIATE_API_KEY = os.getenv("WEAVIATE_API_KEY")
if not WEAVIATE_CLUSTER_URL or not WEAVIATE_API_KEY:
    raise SystemExit("Set WEAVIATE_CLUSTER_URL and WEAVIATE_API_KEY and re-run.")

_here = Path(__file__).resolve().parent
csv_path = _here / "Data" / "DB files" / "Exercise Database Mapping - main.csv"
doc_path = str(csv_path)
with open(csv_path, newline="", encoding="utf-8") as _f:
    exercise_rows: List[Dict[str, str]] = list(csv.DictReader(_f, skipinitialspace=True))



client = weaviate.connect_to_weaviate_cloud(
    cluster_url=WEAVIATE_CLUSTER_URL,
    auth_credentials=Auth.api_key(WEAVIATE_API_KEY),
    headers={"X-OpenAI-Api-Key": os.getenv("OPENAI_API_KEY", "")},
)


def ingest(rows: List[Dict[str, Any]], batch_size: int = 200) -> None:
    inserted = ingest_csv_rows(client, rows, batch_size=batch_size)
    print(f"Inserted {inserted} objects into Exercise collection.")


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description="AI Fitness Assistant")
        action = parser.add_mutually_exclusive_group()
        action.add_argument("--start-chat", dest="start_chat", action="store_true", help="Start interactive chat only")
        action.add_argument("--ensure-collection", dest="ensure_collection", action="store_true", help="Ensure the Exercise collection exists only")
        action.add_argument("--ingest", dest="ingest_on_start", action="store_true", help="Ingest CSV data only")
        action.add_argument("--recreate-collection", dest="recreate_collection", action="store_true", help="Delete and recreate the 'Exercise' collection only")
        action.add_argument("--upload-support", dest="upload_support", action="store_true", help="Upload support.txt into SupportFAQ collection only")
        action.add_argument("--ingest-knowledge", dest="ingest_knowledge", action="store_true", help="Ingest knowledge (PDF/TXT) from a path into Knowledge collection only")
        parser.add_argument("--path", dest="path", type=str, default=str((_here / "Data" / "Books")), help="Path to file/folder for knowledge ingestion")
        parser.add_argument("--debug", dest="debug", action="store_true", help="Enable verbose debug logs in chat/substitution pipeline")
        parser.set_defaults(start_chat=False, ensure_collection=False, ingest_on_start=False, recreate_collection=False, debug=False)
        args, _ = parser.parse_known_args()

        # Single-action modes (mutually exclusive)
        if args.start_chat:
            chat_loop(client, debug=args.debug)
        elif args.ensure_collection:
            print("Ensuring collection exists…")
            ensure_collection_exists(client)
            try:
                collections = getattr(client.collections, "list_all")()
                names = ", ".join([getattr(c, "name", str(c)) for c in collections])
                print(f"Collection Exist: {names}")
            except Exception:
                # Fallback if listing is unavailable
                status = "Yes" if client.collections.exists("Exercise") else "No"
                print(f"Collection Exist: Exercise={status}")
        elif args.ingest_on_start:
            ensure_collection_exists(client)
            print(f"Preparing to ingest {len(exercise_rows)} rows…")
            ingest(exercise_rows, batch_size=200)
            print("Ingestion complete.")
        elif args.recreate_collection:
            os.environ["FORCE_RECREATE_COLLECTION"] = "1"
            print("Recreating 'Exercise' collection…")
            ensure_collection_exists(client)
            print("Recreation complete.")
        elif args.upload_support:
            # Upload support.txt into SupportFAQ
            support_path = _here / "Data" / "Rag support" / "support.txt"
            count = upload_support_from_file(client, str(support_path))
            print(f"Uploaded/updated {count} support items.")
        elif args.ingest_knowledge:
            # Ingest PDFs/TXTs under the given path
            count = ingest_knowledge_from_path(client, args.path)
            print(f"Ingested {count} knowledge chunks from {args.path}.")
        else:
            # Default behavior (no explicit action): ensure collection and start chat
            ensure_collection_exists(client)
            chat_loop(client, debug=args.debug)
    finally:
        try:
            client.close()
        except Exception:
            pass