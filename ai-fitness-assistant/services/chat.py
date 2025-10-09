import os
from typing import Any, Dict, List

from langchain_openai import ChatOpenAI
from prompts.router import ROUTER_PROMPT
import json as _json

from prompts.prompt import SYSTEM_PROMPT
from services.rag import build_context_from_weaviate
from services.rag import (
    search_variations_by_name_contains,
    search_by_muscles_and_equipment,
    rank_alternatives_with_llm,
)
from services.knowledge import search_knowledge


def openai_chat(messages: List[Dict[str, str]]) -> str:
    llm = ChatOpenAI(api_key=os.getenv("OPENAI_API_KEY"), model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.3)
    resp = llm.invoke(messages)
    return (resp.content or "").strip()


def route_query(user_input: str) -> Dict[str, Any]:
    """Return routing + extraction as a dict from a single LLM call."""
    llm = ChatOpenAI(api_key=os.getenv("OPENAI_API_KEY"), model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)
    router_prompt = ROUTER_PROMPT.replace("{user}", user_input)
    raw = llm.invoke([{"role": "user", "content": router_prompt}]).content or "{}"
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = txt.strip("`").strip()
        if txt.lower().startswith("json"):
            txt = "\n".join(txt.splitlines()[1:]).strip()
    try:
        data = _json.loads(txt)
    except Exception:
        s = txt.find("{"); e = txt.rfind("}")
        data = _json.loads(txt[s:e+1]) if s!=-1 and e!=-1 else {"route":"workout"}
    # Coerce defaults
    route = str(data.get("route") or "workout").strip().lower()
    if route not in {"workout","knowledge"}:
        route = "workout"
    data["route"] = route
    for k in ["is_substitution"]:
        data[k] = bool(data.get(k, False))
    for k in ["muscle_groups","include_equipment","exclude_equipment"]:
        v = data.get(k, [])
        if isinstance(v, list):
            data[k] = [str(x).strip().lower() for x in v if str(x).strip()]
        elif v is None:
            data[k] = []
        else:
            data[k] = [str(v).strip().lower()] if str(v).strip() else []
    ex = data.get("exercise_name")
    data["exercise_name"] = (str(ex).strip() or None) if isinstance(ex, str) else None
    return data


def chat_loop(client, debug: bool = False) -> None:
    print("AI Fitness RAG chat (Weaviate). Type 'exit' to quit. Type 'reset' to clear memory.\n")
    history: List[Dict[str, str]] = []
    max_history = 12
    
    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_input:
            continue
        low = user_input.lower()
        if low in {"exit", "quit"}:
            break
        if low == "reset":
            history.clear()
            print("Assistant: Memory cleared.\n")
            continue

        # Get exercise context
        context = build_context_from_weaviate(client, user_input, k=12)
        
        # Route query to determine if it's knowledge or workout
        # Build brief history summary for router context (last few turns)
        hist_lines: List[str] = []
        for m in history[-6:]:
            role = m.get("role")
            content = m.get("content", "")
            if role == "user":
                hist_lines.append(f"User: {content}")
            elif role == "assistant":
                hist_lines.append(f"Assistant: {content}")
        hist_blob = "\n".join(hist_lines)

        r = route_query(user_input if not hist_blob else f"{user_input}")
        if debug:
            print(f"[DEBUG] Router result: {r}")

        # Handle knowledge-only queries
        if r.get("route") == "knowledge":
            if debug:
                print(f"[DEBUG] Searching knowledge for: {user_input}")
            knowledge_hits = search_knowledge(client, user_input, k=3)
            if debug:
                print(f"[DEBUG] Found {len(knowledge_hits)} knowledge hits")
            if knowledge_hits:
                sources = "; ".join([f"{h.get('title','')} (p.{h.get('page',0)})" for h in knowledge_hits])
                print(f"Assistant: {knowledge_hits[0].get('text','').strip()}\nSources: {sources}\n")
                history.append({"role": "user", "content": user_input})
                history.append({"role": "assistant", "content": knowledge_hits[0].get('text','').strip()})
                if len(history) > max_history:
                    history = history[-max_history:]
                continue
            else:
                print("Assistant: I don't have specific knowledge about that topic in my training materials.\n")
                continue

        # Handle workout queries (with substitution detection)
        messages: List[Dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        if history:
            messages.append({
                "role": "system",
                "content": (
                    "Conversation so far (use for continuity, do not repeat verbatim):\n" +
                    "\n".join([f"User: {m['content']}" if m["role"]=="user" else f"Assistant: {m['content']}" for m in history[-max_history:]])
                ),
            })
        messages.append({
            "role": "user",
            "content": (
                "Use only exercises from the CONTEXT below. Keep it friendly and simple. "
                "Offer a couple of options and suggest sets/reps plainly.\n\n"
                f"CONTEXT:\n{context}\n\n"
                f"USER_QUERY: {user_input}\n"
            ),
        })

        # Substitution extractor
        sub = {
            "is_substitution": r.get("is_substitution", False),
            "exercise_name": r.get("exercise_name"),
            "muscle_groups": r.get("muscle_groups", []),
            "include_equipment": r.get("include_equipment", []),
            "exclude_equipment": r.get("exclude_equipment", []),
        }
        # Fallback enrichment from recent chat ONLY when substitution is intended
        if sub.get("is_substitution") and (not sub["exercise_name"] or not sub["muscle_groups"]):
            # Look back over user turns starting from the one just before current
            prior_users: List[str] = [m.get("content", "") for m in history[::-1] if m.get("role") == "user"]
            # Infer muscle groups from the nearest prior message that mentions any
            if not sub["muscle_groups"]:
                muscle_map = {
                    "chest": ["chest", "pec", "pectoralis"],
                    "back": ["back", "lats", "latissimus"],
                    "legs": ["legs", "quads", "quadriceps", "hamstrings", "glutes", "calves"],
                    "shoulders": ["shoulder", "delts", "deltoid"],
                    "biceps": ["bicep", "biceps"],
                    "triceps": ["tricep", "triceps"],
                    "core": ["core", "abs", "abdominals", "obliques"],
                }
                for text in prior_users:
                    low = text.lower()
                    found: List[str] = []
                    for canon, toks in muscle_map.items():
                        if any(t in low for t in toks):
                            found.append(canon)
                    if found:
                        # Use only the closest prior mention; dedupe while preserving order
                        seen: set[str] = set()
                        ordered = [x for x in found if not (x in seen or seen.add(x))]
                        sub["muscle_groups"] = ordered[:3]
                        break
            # Infer exercise name from the nearest prior message that matches any exercise
            if not sub["exercise_name"]:
                for text in prior_users:
                    try:
                        vars = search_variations_by_name_contains(client, text, max_results=1)
                    except Exception:
                        vars = []
                    if vars:
                        sub["exercise_name"] = vars[0].get("legacy_name") or vars[0].get("base_exercise_refined")
                        break
        if debug:
            print(f"[DEBUG] Substitution (from router): {sub}")
        if sub.get("is_substitution"):
            # Attempt source by name first if provided
            source = None
            if sub.get("exercise_name"):
                try:
                    vars = search_variations_by_name_contains(client, sub["exercise_name"], max_results=10)
                    if debug:
                        print(f"[DEBUG] Name-contains candidates: {[v.get('legacy_name') for v in vars]}")
                    if vars:
                        # choose closest by name
                        import difflib as _df
                        q = sub["exercise_name"].lower().strip()
                        best, best_score = None, -1.0
                        for v in vars:
                            n1 = (v.get("legacy_name") or "").lower().strip()
                            n2 = (v.get("base_exercise_refined") or "").lower().strip()
                            sc = max(_df.SequenceMatcher(None, q, n1).ratio(), _df.SequenceMatcher(None, q, n2).ratio())
                            if sc > best_score:
                                best, best_score = v, sc
                        source = best
                except Exception:
                    source = None

            include_eq = sub.get("include_equipment") or []
            exclude_eq = sub.get("exclude_equipment") or []
            muscles = sub.get("muscle_groups") or []
            if not muscles and source:
                muscles = source.get("primary_muscle_group") or []

            if muscles:
                cands = search_by_muscles_and_equipment(
                    client,
                    primary_muscles=muscles,
                    equipment=None,
                    include_equipment=include_eq,
                    exclude_equipment=exclude_eq,
                    limit=20,
                )
                if debug:
                    print(f"[DEBUG] Retrieved {len(cands)} candidates for muscles={muscles}, include={include_eq}, exclude={exclude_eq}")
                if not cands:
                    print("Assistant: I couldn't find suitable alternatives with those constraints.\n")
                    continue
                ranked = rank_alternatives_with_llm(source or {"legacy_name": ", ".join(muscles)}, cands[:8])
                if debug:
                    print(f"[DEBUG] Ranked {len(ranked)} alternatives via LLM")
                # Print succinctly
                print("Assistant:")
                for i, alt in enumerate(ranked[:3], 1):
                    name = alt.get('legacy_name') or alt.get('base_exercise_refined') or alt.get('base_exercise') or 'Unknown'
                    pm = ", ".join(alt.get('primary_muscle_group', []) or [])
                    eq = alt.get('equipment_name') or alt.get('equipment_with_roles') or 'None'
                    why = alt.get('_reasoning', '')
                    print(f"{i}. {name} | Muscles: {pm} | Equipment: {eq}\n   Why: {why}")
                print()
                history.append({"role": "user", "content": user_input})
                history.append({"role": "assistant", "content": "Substitution suggestions provided."})
                if len(history) > max_history:
                    history = history[-max_history:]
                continue
            # If no muscles detected at all, fallback to normal flow

        try:
            answer = openai_chat(messages)
            print(f"Assistant: {answer}\n")
            history.append({"role": "user", "content": user_input})
            history.append({"role": "assistant", "content": answer})
            if len(history) > max_history:
                history = history[-max_history:]
        except Exception as e:
            print(f"Assistant (error): {e}\n")


