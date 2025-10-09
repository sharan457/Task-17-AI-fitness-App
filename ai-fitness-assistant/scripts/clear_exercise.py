import os
from pathlib import Path

import weaviate
from weaviate.classes.init import Auth
import sys

# Ensure project root is on sys.path to resolve 'services' package when run from scripts/
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.ingestion import ensure_collection_exists


def load_env_from_dotenv() -> None:
    here = Path(__file__).resolve().parent.parent
    for candidate in [here / ".env", here.parent / ".env"]:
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


def main() -> None:
    load_env_from_dotenv()

    cluster_url = os.getenv("WEAVIATE_CLUSTER_URL")
    api_key = os.getenv("WEAVIATE_API_KEY")
    hf_token = os.getenv("HF_TOKEN")
    if not cluster_url or not api_key:
        raise SystemExit("Set WEAVIATE_CLUSTER_URL and WEAVIATE_API_KEY in environment.")

    client = weaviate.connect_to_weaviate_cloud(
        cluster_url=cluster_url,
        auth_credentials=Auth.api_key(api_key),
        headers={"X-HuggingFace-Api-Key": hf_token} if hf_token else None,
    )
    try:
        print("Connected. is_ready():", client.is_ready())
        if client.collections.exists("Exercise"):
            print("Deleting 'Exercise' collection…")
            client.collections.delete("Exercise")
            # Wait until gone
            import time as _t
            for _ in range(20):
                if not client.collections.exists("Exercise"):
                    break
                _t.sleep(0.5)
            print("Deleted.")
        else:
            print("'Exercise' collection does not exist. Nothing to delete.")

        if os.getenv("RECREATE_AFTER_CLEAR", "0") in {"1", "true", "True", "yes"}:
            print("Recreating empty 'Exercise' collection…")
            ensure_collection_exists(client)
            print("Recreated.")
    finally:
        try:
            client.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()


