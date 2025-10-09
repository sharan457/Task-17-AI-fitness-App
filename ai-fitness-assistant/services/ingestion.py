import os
from typing import Any, Dict, Iterable, List

from weaviate.classes.config import Property, DataType, Configure


DEFAULT_PROPERTIES = [
    # Core identification and display
    "legacy_id",
    "legacy_name",
    "base_exercise_refined",
    "base_exercise",
    "category",
    "major_muscle_group",
    # Muscles
    "primary_muscle_group",
    "secondary_muscle_group",
    "tertiary_muscle_group",
    "minor_muscle_group",
    # Equipment
    "equipment_name",
    "equipment_with_roles",
    # Flags and counts
    "unilateral",
    "weighted",
    "isometric",
    "cardio",
    "yoga_pose",
    "stretch",
    "blueprint_count",
    "record_count",
    # Derived/meta
    "derived_bench_angle",
    "derived_stance_width",
    "derived_grip_width",
    "derived_pulley_height",
    "derived_body_position",
    "derived_grip_orientation",
    "derived_plane_of_motion",
    "derived_load_position",
    "derived_body_position_tags",
    # Misc
    "trainer",
    "video",
    "is_video",
]


def _as_bool(value: str | bool | None) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = value.strip().lower()
    if text in {"true", "yes", "y", "1"}:
        return True
    if text in {"false", "no", "n", "0"}:
        return False
    return None


def _as_list(value: Any) -> List[str] | None:
    if value is None:
        return None
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    parts = [p.strip() for p in str(value).replace(";", ",").split(",")]
    parts = [p for p in parts if p]
    return parts if parts else None


_TRAINER_NAMES = ["sharan", "sam", "kevin", "hari"]


def _assign_trainer(row: Dict[str, Any], fallback_key: str | None) -> str:
    # Prefer explicit CSV field if present
    for key in ("trainer", "coach", "assigned_trainer"):
        if key in row and str(row.get(key) or "").strip():
            return str(row[key]).strip()
    # Deterministic assignment based on a stable key
    base = (row.get("legacy_id") or row.get("base_exercise_refined") or row.get("base_exercise") or fallback_key or "0")
    try:
        idx = abs(hash(str(base))) % len(_TRAINER_NAMES)
    except Exception:
        idx = 0
    return _TRAINER_NAMES[idx]


def map_row_to_exercise_object(row: Dict[str, Any]) -> Dict[str, Any]:
    # Normalize keys/values
    row = { (k or "").strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() }

    legacy_name = row.get("legacy_name") or row.get("base_exercise_refined") or row.get("base_exercise") or ""
    primary = _as_list(row.get("primary_muscle_group"))
    secondary = _as_list(row.get("secondary_muscle_group") or "")

    # Equipment as provided
    equipment_name = row.get("equipment_name") or ""
    equipment_with_roles = row.get("equipment_with_roles") or ""

    # Booleans
    unilateral = _as_bool(row.get("unilateral"))
    weighted = _as_bool(row.get("weighted"))
    isometric = _as_bool(row.get("isometric"))
    cardio = _as_bool(row.get("cardio"))
    yoga_pose = _as_bool(row.get("yoga / pose") or row.get("yoga_pose"))
    stretch = _as_bool(row.get("stretch"))

    # Counts
    def _as_int(val: Any) -> int | None:
        try:
            if val is None or str(val).strip() == "":
                return None
            return int(str(val).strip())
        except Exception:
            return None

    blueprint_count = _as_int(row.get("blueprint_count"))
    record_count = _as_int(row.get("record_count"))

    trainer = _assign_trainer(row, legacy_name)

    obj = {
        # Identification
        "legacy_id": str(row.get("legacy_id") or "").strip() or None,
        "legacy_name": legacy_name,
        "base_exercise_refined": row.get("base_exercise_refined") or None,
        "base_exercise": row.get("base_exercise") or None,
        "category": row.get("Category") or row.get("category") or None,
        "major_muscle_group": row.get("major_muscle_group") or None,
        # Muscles
        "primary_muscle_group": primary,
        "secondary_muscle_group": secondary,
        "tertiary_muscle_group": _as_list(row.get("tertiary_muscle_group") or ""),
        "minor_muscle_group": _as_list(row.get("minor_muscle_group") or ""),
        # Equipment
        "equipment_name": equipment_name or None,
        "equipment_with_roles": equipment_with_roles or None,
        # Flags
        "unilateral": unilateral,
        "weighted": weighted,
        "isometric": isometric,
        "cardio": cardio,
        "yoga_pose": yoga_pose,
        "stretch": stretch,
        # Counts
        "blueprint_count": blueprint_count,
        "record_count": record_count,
        # Dates/ids/meta
        "last_blueprint_created_at": row.get("last_blueprint_created_at") or None,
        "last_record_created_at": row.get("last_record_created_at") or None,
        "major_muscle_group_id": row.get("major_muscle_group_id") or None,
        # Derived
        "derived_bench_angle": row.get("derived_bench_angle") or None,
        "derived_stance_width": row.get("derived_stance_width") or None,
        "derived_grip_width": row.get("derived_grip_width") or None,
        "derived_pulley_height": row.get("derived_pulley_height") or None,
        "derived_body_position": row.get("derived_body_position") or None,
        "derived_grip_orientation": row.get("derived_grip_orientation") or None,
        "derived_plane_of_motion": row.get("derived_plane_of_motion") or None,
        "derived_load_position": row.get("derived_load_position") or None,
        "derived_body_position_tags": row.get("derived_body_position_tags") or None,
        # Extra
        "trainer": trainer,
        "video": row.get("video") or None,
        "is_video": _as_bool(row.get("is_video")) if row.get("is_video") is not None else False,
    }
    return {k: v for k, v in obj.items() if v is not None}


def chunk_iterable(items: Iterable[Any], size: int) -> Iterable[List[Any]]:
    batch: List[Any] = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def ensure_collection_exists(client) -> None:
    force_recreate = os.getenv("FORCE_RECREATE_COLLECTION", "0") in {"1", "true", "True", "yes"}
    if client.collections.exists("Exercise") and force_recreate:
        try:
            print("FORCE_RECREATE_COLLECTION is set, deleting existing 'Exercise' collection…")
            client.collections.delete("Exercise")
            for _ in range(20):
                if not client.collections.exists("Exercise"):
                    break
                import time as _t
                _t.sleep(0.5)
        except Exception as _e:
            print(f"Failed to delete existing collection: {_e}")

    if not client.collections.exists("Exercise"):
        props = [
            # Identification
            Property(name="legacy_id", data_type=DataType.TEXT),
            Property(name="legacy_name", data_type=DataType.TEXT),
            Property(name="base_exercise_refined", data_type=DataType.TEXT),
            Property(name="base_exercise", data_type=DataType.TEXT),
            Property(name="category", data_type=DataType.TEXT),
            Property(name="major_muscle_group", data_type=DataType.TEXT),
            # Muscles
            Property(name="primary_muscle_group", data_type=DataType.TEXT_ARRAY),
            Property(name="secondary_muscle_group", data_type=DataType.TEXT_ARRAY),
            Property(name="tertiary_muscle_group", data_type=DataType.TEXT_ARRAY),
            Property(name="minor_muscle_group", data_type=DataType.TEXT_ARRAY),
            # Equipment
            Property(name="equipment_name", data_type=DataType.TEXT),
            Property(name="equipment_with_roles", data_type=DataType.TEXT),
            # Flags and counts
            Property(name="unilateral", data_type=DataType.BOOL),
            Property(name="weighted", data_type=DataType.BOOL),
            Property(name="isometric", data_type=DataType.BOOL),
            Property(name="cardio", data_type=DataType.BOOL),
            Property(name="yoga_pose", data_type=DataType.BOOL),
            Property(name="stretch", data_type=DataType.BOOL),
            Property(name="blueprint_count", data_type=DataType.INT),
            Property(name="record_count", data_type=DataType.INT),
            # Dates/ids/meta
            Property(name="last_blueprint_created_at", data_type=DataType.TEXT),
            Property(name="last_record_created_at", data_type=DataType.TEXT),
            Property(name="major_muscle_group_id", data_type=DataType.TEXT),
            # Derived
            Property(name="derived_bench_angle", data_type=DataType.TEXT),
            Property(name="derived_stance_width", data_type=DataType.TEXT),
            Property(name="derived_grip_width", data_type=DataType.TEXT),
            Property(name="derived_pulley_height", data_type=DataType.TEXT),
            Property(name="derived_body_position", data_type=DataType.TEXT),
            Property(name="derived_grip_orientation", data_type=DataType.TEXT),
            Property(name="derived_plane_of_motion", data_type=DataType.TEXT),
            Property(name="derived_load_position", data_type=DataType.TEXT),
            Property(name="derived_body_position_tags", data_type=DataType.TEXT),
            # Extra
            Property(name="trainer", data_type=DataType.TEXT),
            Property(name="video", data_type=DataType.TEXT),
            Property(name="is_video", data_type=DataType.BOOL),
        ]
        client.collections.create(
            name="Exercise",
            description="A catalog of fitness exercises with muscles, equipment, and metadata.",
            properties=props,
            # Use OpenAI vectorizer for vector + hybrid search
            vectorizer_config=Configure.Vectorizer.text2vec_openai(),
            inverted_index_config=Configure.inverted_index(),
        )
        for _ in range(20):
            if client.collections.exists("Exercise"):
                break
            import time as _t
            _t.sleep(0.5)


def ingest_csv_rows(client, rows: List[Dict[str, Any]], batch_size: int = 200) -> int:
    objects = [map_row_to_exercise_object(r) for r in rows]
    # Keep only rows that have a displayable legacy_name (or base name fallback)
    objects = [
        o for o in objects
        if (o.get("legacy_name") )
    ]
    coll = client.collections.get("Exercise")
    inserted = 0
    for group in chunk_iterable(objects, batch_size):
        try:
            coll.data.insert_many(group)
            inserted += len(group)
        except Exception as e:
            print(f"Batch insert failed: {e}")
    return inserted


