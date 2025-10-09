import os
from typing import Any, Dict, List

import weaviate
from weaviate.exceptions import WeaviateQueryError
from weaviate.classes.query import Filter
from langchain_openai import ChatOpenAI

from services.ingestion import DEFAULT_PROPERTIES


def hybrid_search(client: weaviate.WeaviateClient, query: str, k: int = 8, alpha: float = 0.5, trainer: str | None = None) -> List[Dict[str, Any]]:
    if not client.collections.exists("Exercise"):
        raise RuntimeError("Exercise collection does not exist; create/ingest before querying.")
    coll = client.collections.get("Exercise")
    try:
        where_filter = None
        if trainer:
            where_filter = Filter.by_property("trainer").equal(trainer)
        result = coll.query.hybrid(
            query=query,
            limit=k,
            alpha=alpha,
            return_properties=DEFAULT_PROPERTIES,
            filters=where_filter,
        )
        hits: List[Dict[str, Any]] = []
        for o in result.objects or []:
            hits.append(dict(o.properties or {}))
        return hits
    except WeaviateQueryError:
        result = coll.query.bm25(
            query=query,
            limit=k,
            return_properties=DEFAULT_PROPERTIES,
            filters=where_filter,
        )
        hits: List[Dict[str, Any]] = []
        for o in result.objects or []:
            hits.append(dict(o.properties or {}))
        return hits
 


def _normalize_text(value: str) -> str:
    return (value or "").strip().lower()


def _safe_list_str(values: Any) -> List[str]:
    if not values:
        return []
    if isinstance(values, list):
        return [str(v).strip() for v in values if str(v).strip()]
    return [str(values).strip()]


def _find_exercise_by_name(client: weaviate.WeaviateClient, name: str) -> Dict[str, Any] | None:
    if not client.collections.exists("Exercise"):
        return None
    coll = client.collections.get("Exercise")
    try:
        result = coll.query.bm25(
            query=name,
            limit=10,
            return_properties=DEFAULT_PROPERTIES,
        )
        exact = None
        name_norm = _normalize_text(name)
        for o in result.objects or []:
            props = dict(o.properties or {})
            if _normalize_text(props.get("legacy_name", "")) == name_norm:
                exact = props
                break
        if exact:
            return exact
        if result.objects:
            return dict(result.objects[0].properties or {})
    except Exception:
        pass
    return None


def _normalize_for_contains(value: str) -> str:
    return (value or "").strip().lower().replace(" ", "").replace("-", "")


def search_variations_by_name_contains(
    client: weaviate.WeaviateClient,
    search_term: str,
    max_results: int = 10,
) -> List[Dict[str, Any]]:
    """Return up to max_results exercises whose legacy_name or base_exercise_refined
    contains the user query (case-insensitive, ignoring spaces/hyphens).

    Strategy:
    - Broad BM25(query, limit=200)
    - Filter locally by normalized contains on legacy_name/base_exercise_refined
    - Fallback: BM25 per token (min 3 chars), merge and filter
    """
    if not client.collections.exists("Exercise"):
        return []
    coll = client.collections.get("Exercise")

    def _bm25(q: str):
        return coll.query.bm25(
            query=q,
            limit=200,
            return_properties=DEFAULT_PROPERTIES,
        )

    q_norm = _normalize_for_contains(search_term)
    matches: List[Dict[str, Any]] = []

    try:
        res = _bm25(search_term)
        for o in (res.objects or []):
            props = dict(o.properties or {})
            ln = _normalize_for_contains(props.get("legacy_name", ""))
            rf = _normalize_for_contains(props.get("base_exercise_refined", ""))
            if q_norm and (q_norm in ln or q_norm in rf):
                matches.append(props)
    except Exception:
        pass

    if not matches:
        tokens = [t for t in search_term.replace("-", " ").split() if len(t.strip()) >= 3]
        seen: set[tuple[str, str]] = set()
        merged: List[Dict[str, Any]] = []
        for tok in tokens:
            try:
                tr = _bm25(tok)
            except Exception:
                continue
            for o in (tr.objects or []):
                props = dict(o.properties or {})
                key = (str(props.get("legacy_id", "")), props.get("legacy_name", ""))
                if key in seen:
                    continue
                seen.add(key)
                merged.append(props)
        norm_tokens = [_normalize_for_contains(t) for t in tokens]
        for props in merged:
            ln = _normalize_for_contains(props.get("legacy_name", ""))
            rf = _normalize_for_contains(props.get("base_exercise_refined", ""))
            if any(t in ln or t in rf for t in norm_tokens):
                matches.append(props)

    return matches[:max_results]


def _expand_query_with_target_muscles(user_input: str) -> str:
    text = _normalize_text(user_input)
    targets: List[str] = []
    if any(t in text for t in ["chest", "push"]):
        targets.extend(["chest", "pectoralis"])
    if any(t in text for t in ["back", "pull"]):
        targets.extend(["back", "lats", "latissimus"])
    if any(t in text for t in ["legs", "lower body"]):
        targets.extend(["quadriceps", "hamstrings", "glutes", "calves"])
    if any(t in text for t in ["shoulder", "delts", "deltoid"]):
        targets.extend(["deltoids", "shoulders"])
    if any(t in text for t in ["arm", "bicep", "biceps"]):
        targets.extend(["biceps"])
    if any(t in text for t in ["tricep", "triceps"]):
        targets.extend(["triceps"])
    if any(t in text for t in ["core", "abs", "abdominals"]):
        targets.extend(["core", "abs", "abdominals", "obliques"])
    if not targets:
        return user_input
    return f"{user_input} primary_muscles: {' '.join(sorted(set(targets)))}"


def _tokenize(text: str) -> List[str]:
    import re as _re
    return [t for t in _re.findall(r"[a-zA-Z][a-zA-Z0-9\-]+", _normalize_text(text)) if len(t) > 1]


def _equipment_compat_score(candidate_equipment: List[str], user_input: str, user_profile: Dict[str, Any] | None) -> float:
    cand = { _normalize_text(e) for e in (candidate_equipment or []) }
    score = 0.0
    tokens = set(_tokenize(user_input))
    score += float(len(cand & tokens)) * 2.0
    if user_profile and user_profile.get("available_equipment"):
        avail = { _normalize_text(e) for e in _safe_list_str(user_profile.get("available_equipment")) }
        if cand & avail:
            score += 3.0
        else:
            score -= 2.0
    if candidate_equipment:
        score += 1.0 / max(1, len(candidate_equipment))
    else:
        score += 0.5
    if user_profile and user_profile.get("gym_access") is False:
        score -= 0.5 * max(0, len(candidate_equipment or []) - 1)
    return score


def _find_alternatives_same_primary(client: weaviate.WeaviateClient, source_ex: Dict[str, Any], user_input: str, user_profile: Dict[str, Any] | None, limit: int = 12) -> List[Dict[str, Any]]:
    if not source_ex:
        return []
    if not client.collections.exists("Exercise"):
        return []
    coll = client.collections.get("Exercise")
    primary = _safe_list_str(source_ex.get("primary_muscle_group"))
    query = " ".join(primary) or (source_ex.get("category") or "")
    try:
        result = coll.query.bm25(
            query=query or (source_ex.get("name") or ""),
            limit=limit,
            return_properties=DEFAULT_PROPERTIES,
        )
        candidates: List[Dict[str, Any]] = []
        src_name_norm = _normalize_text(source_ex.get("name", ""))
        for o in result.objects or []:
            props = dict(o.properties or {})
            if _normalize_text(props.get("legacy_name", "")) == src_name_norm:
                continue
            p = set([_normalize_text(x) for x in _safe_list_str(props.get("primary_muscle_group"))])
            if not p:
                continue
            if any(_normalize_text(m) in p for m in primary):
                candidates.append(props)
        primary_set = { _normalize_text(m) for m in primary }
        def _score(item: Dict[str, Any]) -> float:
            item_primary = { _normalize_text(x) for x in _safe_list_str(item.get("primary_muscle_group")) }
            primary_overlap = float(len(primary_set & item_primary))
            equip = _safe_list_str(item.get("equipment"))
            equip_score = _equipment_compat_score(equip, user_input, user_profile)
            return primary_overlap * 3.0 + equip_score
        candidates.sort(key=_score, reverse=True)
        return candidates[:limit]
    except Exception:
        return []


def search_by_muscles_and_equipment(
    client: weaviate.WeaviateClient,
    primary_muscles: List[str],
    equipment: str | None = None,
    include_equipment: List[str] | None = None,
    exclude_equipment: List[str] | None = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    """Common retrieval: BM25 over muscles (+ optional equipment term), with local
    filters and simple ranking. Returns up to `limit` exercise objects.

    - Query = "<muscle tokens> [equipment]"
    - Local filter: must share at least one primary muscle with provided list
    - If equipment provided, must reference that equipment (substring match in
      equipment fields)
    - Rank: primary overlap count desc
    """
    if not client.collections.exists("Exercise"):
        return []
    coll = client.collections.get("Exercise")

    def _norm(s: str) -> str:
        return (s or "").strip().lower()

    def _as_list(v: Any) -> List[str]:
        if not v:
            return []
        if isinstance(v, list):
            return [str(x) for x in v]
        return [str(v)]

    def _equip_bag(props: Dict[str, Any]) -> List[str]:
        bag: List[str] = []
        for fld in ("equipment_name", "equipment_with_roles"):
            for val in _as_list(props.get(fld)):
                txt = _norm(val)
                bag.append(txt)
                for part in [p.strip() for p in txt.replace("|", ",").split(",") if p.strip()]:
                    bag.append(_norm(part))
        return bag

    def _equip_match_include_exclude(props: Dict[str, Any]) -> bool:
        bag = _equip_bag(props)
        # include rule (single string legacy support)
        if equipment:
            inc = _norm(equipment)
            if inc and not any(inc in b for b in bag):
                return False
        # include set
        if include_equipment:
            inc_set = [_norm(x) for x in include_equipment if _norm(x)]
            if inc_set and not any(any(inc in b for inc in inc_set) for b in bag):
                return False
        # exclude set
        if exclude_equipment:
            exc_set = [_norm(x) for x in exclude_equipment if _norm(x)]
            for ex in exc_set:
                if any(ex in b for b in bag):
                    return False
        return True

    primary_norm = {_norm(m) for m in _as_list(primary_muscles) if _norm(m)}
    if not primary_norm:
        return []

    query_tokens = sorted(primary_norm)
    if equipment:
        query_tokens.append(equipment)
    if include_equipment:
        query_tokens.extend(include_equipment)
    query = " ".join(query_tokens)

    try:
        res = coll.query.bm25(
            query=query,
            limit=max(limit * 3, 40),
            return_properties=DEFAULT_PROPERTIES,
        )
    except Exception:
        return []

    candidates: List[Dict[str, Any]] = []
    for o in (res.objects or []):
        props = dict(o.properties or {})
        item_primary = {_norm(x) for x in _as_list(props.get("primary_muscle_group")) if _norm(x)}
        if not (primary_norm & item_primary):
            continue
        if not _equip_match_include_exclude(props):
            continue
        candidates.append(props)

    def _score(p: Dict[str, Any]) -> float:
        item_primary = {_norm(x) for x in _as_list(p.get("primary_muscle_group")) if _norm(x)}
        overlap = float(len(primary_norm & item_primary))
        return overlap

    candidates.sort(key=_score, reverse=True)
    return candidates[:limit]


def rank_alternatives_with_llm(source_exercise: Dict[str, Any], alternatives: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    llm = ChatOpenAI(api_key=os.getenv("OPENAI_API_KEY"), model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.3)

    def _fmt(ex: Dict[str, Any], prefix: str) -> str:
        def _j(lst: Any) -> str:
            return ", ".join([str(x) for x in (lst or [])]) if isinstance(lst, list) else str(lst or "None")
        name = ex.get("legacy_name") or ex.get("base_exercise_refined") or ex.get("base_exercise") or ""
        return f"{prefix}: {name}\n- Primary muscles: {_j(ex.get('primary_muscle_group'))}\n- Secondary muscles: {_j(ex.get('secondary_muscle_group'))}\n- Equipment: {ex.get('equipment_name') or ex.get('equipment_with_roles') or 'None'}\n- Weighted: {ex.get('weighted', False)}\n- Isometric: {ex.get('isometric', False)}\n- Category: {ex.get('category') or 'None'}\n"

    source_data = _fmt(source_exercise, "SOURCE")
    alts_data = [_fmt(a, f"ALT_{i+1}") for i, a in enumerate(alternatives)]
    prompt = f"""
You are an expert fitness trainer. Given a source exercise and several alternatives, select the BEST 3 alternatives that would be good replacements.

The alternatives should:
1. Target the same primary muscle groups
2. Be suitable replacements (similar movement pattern, difficulty, or equipment)
3. Provide variety in equipment or technique if possible

SOURCE EXERCISE:
{source_data}

ALTERNATIVES:
{chr(10).join(alts_data)}

Please select exactly 3 alternatives and provide reasoning for each choice. Format your response as:

RANK 1: ALT_X
REASONING: [Why this is the best alternative - consider muscle targeting, movement similarity, equipment accessibility, etc.]

RANK 2: ALT_Y  
REASONING: [Why this is a good second choice]

RANK 3: ALT_Z
REASONING: [Why this is a good third choice]

Focus on practical replacement value and muscle group targeting.
"""
    try:
        resp = llm.invoke([{"role": "user", "content": prompt}]).content or ""
        lines = (resp or "").split("\n")
        selected: List[Dict[str, Any]] = []
        reasons: List[str] = []
        cur_reason = ""
        for line in lines:
            t = (line or "").strip()
            if t.startswith("RANK") and "ALT_" in t:
                try:
                    num = int(t.split("ALT_")[1].split()[0]) - 1
                    if 0 <= num < len(alternatives):
                        selected.append(alternatives[num])
                except Exception:
                    pass
            elif t.startswith("REASONING:"):
                if cur_reason:
                    reasons.append(cur_reason.strip())
                cur_reason = t.replace("REASONING:", "").strip()
            elif cur_reason and t:
                cur_reason += " " + t
        if cur_reason:
            reasons.append(cur_reason.strip())
        for i, s in enumerate(selected):
            s["_reasoning"] = reasons[i] if i < len(reasons) else "Good alternative targeting similar muscle groups."
        # Safe fallback: if parsing produced no selections, return the first 3 candidates
        if not selected:
            return alternatives[:3]
        return selected[:3]
    except Exception:
        return alternatives[:3]


# extract_substitution_request removed — now included in router output


def detect_conversion_intent(user_input: str) -> Dict[str, Any]:
    text = _normalize_text(user_input)
    keywords = ["convert", "alternative", "swap", "replace", "instead of", "change"]
    is_convert = any(k in text for k in keywords)
    source_name = ""
    import re as _re
    m = _re.search(r"['\"]([^'\"]{2,})['\"]", user_input)
    if m:
        source_name = m.group(1).strip()
    else:
        m2 = _re.search(r"(?:convert|alternative(?:\s+to)?|swap|replace|change)\s+([A-Za-z0-9 \-]+)", text)
        if m2:
            source_name = m2.group(1).strip()
    return {"is_convert": is_convert, "source_name": source_name}


def build_document_text(ex: Dict[str, Any]) -> str:
    parts = [
        f"name: {ex.get('legacy_name','') or ex.get('base_exercise_refined','') or ex.get('base_exercise','')}",
        f"equipment_name: {ex.get('equipment_name','')}",
        f"equipment_with_roles: {ex.get('equipment_with_roles','')}",
        f"primary_muscle_group: {', '.join(ex.get('primary_muscle_group', []) or [])}",
        f"secondary_muscle_group: {', '.join(ex.get('secondary_muscle_group', []) or [])}",
        f"category: {ex.get('category','')}",
        f"weighted: {ex.get('weighted','')}",
        f"isometric: {ex.get('isometric','')}",
        f"trainer: {ex.get('trainer','')}",
    ]
    return " | ".join([p for p in parts if p and not p.endswith(': ')])


def build_conversion_context(client: weaviate.WeaviateClient, user_input: str, user_profile: Dict[str, Any] | None, k: int = 12) -> str:
    info = detect_conversion_intent(user_input)
    if not info.get("is_convert"):
        return ""
    src_name = info.get("source_name")
    source_ex = _find_exercise_by_name(client, src_name) if src_name else None
    if not source_ex:
        source_ex = _find_exercise_by_name(client, user_input)
    if not source_ex:
        return ""
    alts = _find_alternatives_same_primary(client, source_ex, user_input, user_profile, limit=k)
    lines: List[str] = []
    lines.append(build_document_text(source_ex))
    for a in alts:
        lines.append(build_document_text(a))
    return "\n".join(lines[:40])






def _detect_trainer(user_input: str) -> str | None:
    text = user_input.lower()
    for name in ["sharan", "sam", "kevin", "hari"]:
        token = f"for {name}"
        if token in text or name == text.strip():
            return name
    return None


def build_context_from_weaviate(client: weaviate.WeaviateClient, query: str, k: int = 16, user_profile: Dict[str, Any] | None = None) -> str:
    conv_context = build_conversion_context(client, query, user_profile, k=max(6, k))
    if conv_context.strip():
        return conv_context
    expanded_query = _expand_query_with_target_muscles(query)
    trainer = _detect_trainer(query)
    hits = hybrid_search(client, expanded_query, k=k, alpha=0.5, trainer=trainer)
    # Prefer direct name contains matches when present
    try:
        name_hits = search_variations_by_name_contains(client, query, max_results=min(8, k))
    except Exception:
        name_hits = []
    # Merge with name_hits first, de-duplicate by legacy_id + legacy_name
    merged: List[Dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for lst in [name_hits, hits]:
        for h in lst:
            key = (str(h.get("legacy_id", "")), h.get("legacy_name", ""))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            merged.append(h)
    lines = [build_document_text(h) for h in merged[:40]]
    return "\n".join(lines)


