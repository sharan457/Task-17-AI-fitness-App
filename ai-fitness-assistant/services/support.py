import os
import json
from typing import List, Dict, Any

from weaviate.classes.config import Property, DataType, Configure


SUPPORT_COLLECTION = "SupportFAQ"


def ensure_support_collection(client) -> None:
    if client.collections.exists(SUPPORT_COLLECTION):
        return
    client.collections.create(
        name=SUPPORT_COLLECTION,
        description="FAQ support knowledge base with question/answer pairs.",
        properties=[
            Property(name="question", data_type=DataType.TEXT),
            Property(name="answer", data_type=DataType.TEXT),
        ],
        vectorizer_config=Configure.Vectorizer.text2vec_openai(),
        inverted_index_config=Configure.inverted_index(),
    )


def parse_support_txt(text: str) -> List[Dict[str, str]]:
    # Deprecated: kept for reference, not used. We now use LLM-only normalization to avoid loss.
    return []


def upload_support_from_file(client, file_path: str) -> int:
    ensure_support_collection(client)
    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()
    # LLM-only normalization: convert arbitrary text into full Q/A JSON without loss.
    try:
        from langchain_openai import ChatOpenAI
        from prompts.support_ingest import SUPPORT_EXTRACTION_PROMPT
        llm = ChatOpenAI(api_key=os.getenv("OPENAI_API_KEY"), model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)
        prompt = SUPPORT_EXTRACTION_PROMPT.format(text=text)
        resp = llm.invoke([{"role": "user", "content": prompt}])
        content = (resp.content or "").strip()
        parsed = json.loads(content)
        items: List[Dict[str, str]] = []
        for obj in parsed:
            q = str(obj.get("question", "")).strip()
            a = str(obj.get("answer", "")).strip()
            if q and a:
                items.append({"question": q, "answer": a})
    except Exception:
        items = []
    if not items:
        return 0
    coll = client.collections.get(SUPPORT_COLLECTION)
    inserted = 0
    # naive upsert: insert all (Replace on duplicates is not used here; relies on vector search at query time)
    for chunk_start in range(0, len(items), 100):
        batch = items[chunk_start:chunk_start+100]
        try:
            coll.data.insert_many(batch)
            inserted += len(batch)
        except Exception:
            # Insert individually if batch fails
            for it in batch:
                try:
                    coll.data.insert(it)
                    inserted += 1
                except Exception:
                    pass
    return inserted


def search_support(client, query: str, k: int = 3) -> List[Dict[str, Any]]:
    if not client.collections.exists(SUPPORT_COLLECTION):
        return []
    coll = client.collections.get(SUPPORT_COLLECTION)
    try:
        res = coll.query.hybrid(query=query, limit=k, return_properties=["question", "answer"], alpha=0.7)
    except Exception:
        res = coll.query.bm25(query=query, limit=k, return_properties=["question", "answer"])
    hits: List[Dict[str, Any]] = []
    for o in res.objects or []:
        hits.append(dict(o.properties or {}))
    return hits


