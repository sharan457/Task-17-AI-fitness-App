#!/usr/bin/env python3
"""
Exercise Alternative Finder

This script finds the best 3 alternatives for a given exercise name,
targeting the same muscle groups with LLM-powered reasoning.
"""

import os
import sys
import argparse
from pathlib import Path
from typing import List, Dict, Any
from dotenv import load_dotenv

# Add parent directory to path for imports
sys.path.append(str(Path(__file__).parent.parent))

# Load environment variables from .env file
load_dotenv(Path(__file__).parent.parent / ".env")

import weaviate
from langchain_openai import ChatOpenAI
from services.rag import  search_variations_by_name_contains, search_by_muscles_and_equipment
import difflib


def _pick_best_match(search_term: str, candidates: List[Dict[str, Any]]) -> Dict[str, Any] | None:
    """Pick the most similar candidate to the user query by legacy_name only."""
    if not candidates:
        return None
    q = search_term.lower().strip()
    best: Dict[str, Any] | None = None
    best_score = -1.0
    for c in candidates:
        name1 = (c.get("legacy_name") or "").lower().strip()
        name2 = (c.get("base_exercise_refined") or "").lower().strip()
        score = max(
            difflib.SequenceMatcher(None, q, name1).ratio(),
            difflib.SequenceMatcher(None, q, name2).ratio(),
        )
        if score > best_score:
            best_score = score
            best = c
    return best


def _matches_equipment(props: Dict[str, Any], equipment: str) -> bool:
    """Return True if the exercise props reference the given equipment.

    Checks both equipment_name and equipment_with_roles with a case-insensitive
    substring match. Accepts list or string fields.
    """
    if not equipment:
        return True
    needle = (equipment or "").strip().lower()
    if not needle:
        return True
    hay: List[str] = []
    en = props.get("equipment_name")
    ewr = props.get("equipment_with_roles")
    def _as_list(v: Any) -> List[str]:
        if v is None:
            return []
        if isinstance(v, list):
            return [str(x) for x in v]
        return [str(v)]
    for v in _as_list(en) + _as_list(ewr):
        s = (v or "").lower()
        hay.append(s)
        # also split on common separators
        for part in [p.strip().lower() for p in s.replace("|", ",").split(",") if p.strip()]:
            hay.append(part)
    return any(needle in h for h in hay)


def find_exercise_alternatives(
    client: weaviate.WeaviateClient,
    exercise_name: str,
    user_profile: Dict[str, Any] = None,
    equipment: str | None = None,
) -> List[Dict[str, Any]]:
    """Find the best 3 alternatives for a given exercise."""
    
    try:
        # Find variations by legacy_name/base_exercise_refined that contain the user query (shared util)
        variations = search_variations_by_name_contains(client, exercise_name, max_results=10)
        if not variations:
            print(f"❌ No exercises whose legacy_name contains '{exercise_name}' were found.")
            return []

        # Pick the best match (most similar legacy_name to the query)
        source_exercise = _pick_best_match(exercise_name, variations)
        if not source_exercise:
            print(f"❌ Could not select a best match for '{exercise_name}'.")
            return []

        print(f"✅ Selected source exercise: {source_exercise.get('legacy_name', 'Unknown')}")
        
        # Safely handle primary muscles
        primary_list = source_exercise.get('primary_muscle_group', []) or []
        primary_str = ', '.join([str(x) for x in primary_list]) if primary_list else 'None'
        print(f"   Primary muscles: {primary_str}")
        print(f"   Equipment: {source_exercise.get('equipment_name', 'N/A')}")
        print()
        
        # Find alternatives targeting same primary muscles (shared retrieval; equipment-aware)
        alternatives = search_by_muscles_and_equipment(
            client,
            primary_muscles=primary_list,
            equipment=equipment,
            limit=20,
        )
        if equipment:
            print(f"   Equipment filter applied in retrieval: '{equipment}' → {len(alternatives)} candidates")
        
        if not alternatives:
            print("❌ No alternatives found.")
            return []
        
        # Use LLM to select and rank the best 3 alternatives
        best_alternatives = select_best_alternatives_with_llm(source_exercise, alternatives[:8], exercise_name)
        
        return best_alternatives
        
    except Exception as e:
        print(f"❌ Error in find_exercise_alternatives: {e}")
        import traceback
        traceback.print_exc()
        return []


def select_best_alternatives_with_llm(source_exercise: Dict[str, Any], alternatives: List[Dict[str, Any]], original_name: str) -> List[Dict[str, Any]]:
    """Use LLM to select and rank the best 3 alternatives with reasoning."""
    
    llm = ChatOpenAI(
        api_key=os.getenv("OPENAI_API_KEY"), 
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), 
        temperature=0.3
    )
    
    # Prepare exercise data for LLM
    source_data = format_exercise_for_llm(source_exercise, "SOURCE")
    alternatives_data = [format_exercise_for_llm(alt, f"ALT_{i+1}") for i, alt in enumerate(alternatives)]
    
    prompt = f"""
You are an expert fitness trainer. Given a source exercise and several alternatives, select the BEST 3 alternatives that would be good replacements.

The alternatives should:
1. Target the same primary muscle groups
2. Be suitable replacements (similar movement pattern, difficulty, or equipment)
3. Provide variety in equipment or technique if possible

SOURCE EXERCISE:
{source_data}

ALTERNATIVES:
{chr(10).join(alternatives_data)}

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
        response = llm.invoke([{"role": "user", "content": prompt}]).content
        return parse_llm_response(response, alternatives)
    except Exception as e:
        print(f"❌ LLM selection failed: {e}")
        # Fallback: return first 3 alternatives
        return alternatives[:3]


def format_exercise_for_llm(exercise: Dict[str, Any], prefix: str) -> str:
    """Format exercise data for LLM analysis."""
    name = exercise.get('legacy_name', '') or exercise.get('base_exercise_refined', '') or exercise.get('base_exercise', '')
    
    # Safely handle list fields
    primary_list = exercise.get('primary_muscle_group', []) or []
    secondary_list = exercise.get('secondary_muscle_group', []) or []
    
    primary = ', '.join([str(x) for x in primary_list]) if primary_list else 'None'
    secondary = ', '.join([str(x) for x in secondary_list]) if secondary_list else 'None'
    
    equipment = exercise.get('equipment_name', '') or exercise.get('equipment_with_roles', '') or 'None'
    weighted = exercise.get('weighted', False)
    isometric = exercise.get('isometric', False)
    category = exercise.get('category', '') or 'None'
    
    return f"""
{prefix}: {name}
- Primary muscles: {primary}
- Secondary muscles: {secondary}
- Equipment: {equipment}
- Weighted: {weighted}
- Isometric: {isometric}
- Category: {category}
"""


def parse_llm_response(response: str, alternatives: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parse LLM response to extract selected alternatives with reasoning."""
    selected = []
    lines = response.split('\n')
    
    for line in lines:
        line = line.strip()
        if line.startswith('RANK') and 'ALT_' in line:
            try:
                # Extract ALT_X number
                alt_num = int(line.split('ALT_')[1].split()[0]) - 1
                if 0 <= alt_num < len(alternatives):
                    selected.append(alternatives[alt_num])
            except (ValueError, IndexError):
                continue
    
    # Add reasoning from the response
    reasoning_lines = []
    current_reasoning = ""
    
    for line in lines:
        if line.startswith('REASONING:'):
            if current_reasoning:
                reasoning_lines.append(current_reasoning.strip())
            current_reasoning = line.replace('REASONING:', '').strip()
        elif line.startswith('RANK') and current_reasoning:
            reasoning_lines.append(current_reasoning.strip())
            current_reasoning = ""
        elif current_reasoning and line:
            current_reasoning += " " + line
    
    if current_reasoning:
        reasoning_lines.append(current_reasoning.strip())
    
    # Add reasoning to selected alternatives
    for i, alt in enumerate(selected):
        if i < len(reasoning_lines):
            alt['_reasoning'] = reasoning_lines[i]
        else:
            alt['_reasoning'] = "Good alternative targeting similar muscle groups."
    
    return selected[:3]  # Ensure max 3


def print_alternatives(alternatives: List[Dict[str, Any]], original_name: str):
    """Print the selected alternatives with reasoning."""
    if not alternatives:
        print("❌ No alternatives found.")
        return
    
    print(f"🏋️ Best 3 alternatives for '{original_name}':")
    print("=" * 60)
    
    for i, alt in enumerate(alternatives, 1):
        name = alt.get('legacy_name', '') or alt.get('base_exercise_refined', '') or alt.get('base_exercise', '')
        
        # Safely handle list fields
        primary_list = alt.get('primary_muscle_group', []) or []
        primary = ', '.join([str(x) for x in primary_list]) if primary_list else 'None'
        
        equipment = alt.get('equipment_name', '') or alt.get('equipment_with_roles', '') or 'None'
        reasoning = alt.get('_reasoning', 'Good alternative.')
        
        print(f"\n{i}. {name}")
        print(f"   🎯 Primary muscles: {primary}")
        print(f"   🏋️ Equipment: {equipment}")
        print(f"   💡 Why it's good: {reasoning}")


def main():
    parser = argparse.ArgumentParser(description="Find exercise alternatives")
    parser.add_argument("exercise_name", help="Name of the exercise to find alternatives for")
    parser.add_argument("--weaviate-url", default=os.getenv("WEAVIATE_CLUSTER_URL"), help="Weaviate cluster URL")
    parser.add_argument("--weaviate-key", default=os.getenv("WEAVIATE_API_KEY"), help="Weaviate API key")
    parser.add_argument("--openai-key", default=os.getenv("OPENAI_API_KEY"), help="OpenAI API key")
    parser.add_argument("--model", default=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), help="OpenAI model")
    parser.add_argument("--equipment", default=None, help="Optional equipment name to constrain alternatives (e.g., Dumbbells, Barbell)")
    
    args = parser.parse_args()
    
    if not args.openai_key:
        print("❌ OpenAI API key required. Set OPENAI_API_KEY in .env file")
        return 1
    
    if not args.weaviate_url:
        print("❌ Weaviate cluster URL required. Set WEAVIATE_CLUSTER_URL in .env file")
        return 1
    
    if not args.weaviate_key:
        print("❌ Weaviate API key required. Set WEAVIATE_API_KEY in .env file")
        return 1
    
    # Connect to Weaviate
    try:
        client = weaviate.connect_to_weaviate_cloud(
            cluster_url=args.weaviate_url,
            auth_credentials=weaviate.auth.AuthApiKey(args.weaviate_key)
        )
        print(f"✅ Connected to Weaviate cluster")
    except Exception as e:
        print(f"❌ Failed to connect to Weaviate: {e}")
        return 1
    
    try:
        # Find alternatives
        alternatives = find_exercise_alternatives(
            client,
            args.exercise_name,
            equipment=args.equipment,
        )
        
        # Print results
        print_alternatives(alternatives, args.exercise_name)
        
        return 0
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return 1
    finally:
        try:
            client.close()
        except:
            pass


if __name__ == "__main__":
    exit(main())
