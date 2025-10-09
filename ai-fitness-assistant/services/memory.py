import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_openai import ChatOpenAI

from prompts.memory_policy import MEMORY_POLICY_SYSTEM_PROMPT
from weaviate.classes.query import Filter


def _load_or_create_user_id(storage_dir: Path) -> str:
    storage_dir.mkdir(parents=True, exist_ok=True)
    file_path = storage_dir / ".user_id"
    try:
        if file_path.exists():
            return file_path.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    import uuid
    user_id = str(uuid.uuid4())
    try:
        file_path.write_text(user_id, encoding="utf-8")
    except Exception:
        pass
    return user_id


def get_or_create_user_profile(client, user_id: str) -> Dict[str, Any]:
    if not client.collections.exists("UserProfile"):
        # Create a flexible collection if missing; minimal schema so LLM remains in control
        from weaviate.classes.config import Property, DataType, Configure
        client.collections.create(
            name="UserProfile",
            properties=[
                Property(name="user_id", data_type=DataType.TEXT),
                Property(name="display_name", data_type=DataType.TEXT),
                Property(name="profile_text", data_type=DataType.TEXT),
                Property(name="injuries", data_type=DataType.TEXT_ARRAY),
                Property(name="conditions", data_type=DataType.TEXT_ARRAY),
                Property(name="available_equipment", data_type=DataType.TEXT_ARRAY),
                Property(name="gym_access", data_type=DataType.BOOL),
                Property(name="goals", data_type=DataType.TEXT_ARRAY),
                Property(name="dislikes", data_type=DataType.TEXT_ARRAY),
                Property(name="experience_level", data_type=DataType.TEXT),
                Property(name="days_per_week", data_type=DataType.INT),
                Property(name="time_per_session_minutes", data_type=DataType.INT),
                Property(name="preferred_splits", data_type=DataType.TEXT_ARRAY),
                Property(name="constraints", data_type=DataType.TEXT_ARRAY),
                Property(name="notes", data_type=DataType.TEXT),
                Property(name="last_updated", data_type=DataType.DATE),
            ],
            vectorizer_config=Configure.Vectorizer.text2vec_huggingface(),
            inverted_index_config=Configure.inverted_index(),
        )

    coll = client.collections.get("UserProfile")
    res = coll.query.bm25(
        query="profile",
        limit=1,
        return_properties=[
            "user_id","display_name","profile_text","injuries","conditions","available_equipment","gym_access","goals","dislikes","experience_level","days_per_week","time_per_session_minutes","preferred_splits","constraints","notes","last_updated"
        ],
        filters=Filter.by_property("user_id").equal(user_id),
    )
    obj = None
    if res.objects:
        obj = dict(res.objects[0].properties or {})
        obj["_id"] = res.objects[0].uuid

    if obj is None:
        created = {
            "user_id": user_id,
            "last_updated": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        uuid_ = coll.data.insert(created)
        created["_id"] = uuid_
        return created
    return obj


def _apply_op(original: Dict[str, Any], field: str, op: str, value: Any) -> Dict[str, Any]:
    updated = dict(original)
    if op == "set":
        updated[field] = value
    elif op == "set_if_unknown":
        if original.get(field) in (None, "", [], {}):
            updated[field] = value
    elif op == "add_if_absent":
        arr = list(original.get(field) or [])
        if value is None:
            return updated
        if isinstance(value, list):
            for v in value:
                if v not in arr:
                    arr.append(v)
        else:
            if value not in arr:
                arr.append(value)
        updated[field] = arr
    elif op == "remove_if_present":
        arr = [v for v in (original.get(field) or []) if v != value]
        updated[field] = arr
    return updated


def apply_policy_updates(client, profile: Dict[str, Any], policy: Dict[str, Any]) -> Dict[str, Any]:
    updated = dict(profile)
    for upd in policy.get("save_updates", []) or []:
        field = upd.get("field")
        op = upd.get("op")
        value = upd.get("value")
        if not field or not op:
            continue
        updated = _apply_op(updated, field, op, value)

    if policy.get("notes_append"):
        notes = (updated.get("notes") or "").strip()
        snippet = policy["notes_append"].strip()
        joiner = "\n" if notes else ""
        updated["notes"] = f"{notes}{joiner}{snippet}" if snippet else notes

    updated["last_updated"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    # Persist
    coll = client.collections.get("UserProfile")
    uuid_ = updated.get("_id")
    body = {k: v for k, v in updated.items() if k not in {"_id"}}
    if uuid_:
        coll.data.update(uuid=uuid_, properties=body)
    else:
        uuid_ = coll.data.insert(body)
        updated["_id"] = uuid_
    return updated


def run_memory_policy(profile: Dict[str, Any], last_user_message: str, conversation_summary: str = "", clarification_answer: str = "") -> Dict[str, Any]:
    llm = ChatOpenAI(api_key=os.getenv("OPENAI_API_KEY"), model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)
    messages = [
        {"role": "system", "content": MEMORY_POLICY_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({
            "conversation_summary": conversation_summary,
            "last_user_message": last_user_message,
            "clarification_answer": clarification_answer,
            "user_profile": {k: v for k, v in profile.items() if not k.startswith("_")},
        }, ensure_ascii=False)}
    ]
    out = llm.invoke(messages).content or "{}"
    try:
        policy = json.loads(out)
    except Exception:
        policy = {"clarification_needed": False, "clarification_question": None, "save_updates": [], "notes_append": None}
    # Normalize types
    policy.setdefault("clarification_needed", False)
    policy.setdefault("clarification_question", None)
    policy.setdefault("save_updates", [])
    policy.setdefault("notes_append", None)
    return policy


def build_profile_context(profile: Dict[str, Any]) -> str:
    parts: List[str] = []
    def add(label: str, value: Any):
        if value is None:
            return
        if isinstance(value, list) and not value:
            return
        parts.append(f"{label}: {value}")
    add("injuries", ", ".join(profile.get("injuries", []) or []))
    add("conditions", ", ".join(profile.get("conditions", []) or []))
    if profile.get("gym_access") is not None:
        add("gym_access", profile.get("gym_access"))
    add("available_equipment", ", ".join(profile.get("available_equipment", []) or []))
    add("goals", ", ".join(profile.get("goals", []) or []))
    add("dislikes", ", ".join(profile.get("dislikes", []) or []))
    add("experience_level", profile.get("experience_level"))
    return " | ".join(parts)


def resolve_user_id(storage_root: Optional[str] = None) -> str:
    root = Path(storage_root or Path(__file__).resolve().parents[1]) / ".local"
    return _load_or_create_user_id(root)


