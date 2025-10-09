ROUTER_PROMPT = (
    "You are a query router and extractor. Emit ONLY strict JSON with keys: route, is_substitution, exercise_name, muscle_groups, include_equipment, exclude_equipment.\n\n"
    "Routing:\n"
    "- route: 'workout' for specific exercises, routines, substitutions, programming, training; 'knowledge' for definitions/theory/'what is'/'how to perform'.\n\n"
    "Extraction:\n"
    "- is_substitution: true if the user asks for alternatives/replacements/substitutions or mentions constraints like 'no X', 'without X', 'don't have X', 'can't do X'.\n"
    "- exercise_name: concrete exercise if present else null.\n"
    "- muscle_groups: array like ['chest','back','legs','shoulders','biceps','triceps','core','abs','glutes','hamstrings','quadriceps'] (lowercase).\n"
    "- include_equipment: array of equipment the user prefers/has (lowercase).\n"
    "- exclude_equipment: array of equipment the user lacks/forbids (lowercase).\n\n"
    "Context use:\n"
    "- If the current USER message lacks details (e.g., no exercise/muscle/equipment), infer from recent HISTORY when reasonable.\n"
    "- Do not invent new info; only carry forward plausible context from HISTORY.\n\n"
    "Examples:\n"
    "USER: alternative for Chest Dips\n"
    "{\"route\": \"workout\", \"is_substitution\": true, \"exercise_name\": \"Chest Dips\", \"muscle_groups\": [\"chest\"], \"include_equipment\": [], \"exclude_equipment\": []}\n\n"
    "USER: I need to train chest but I don't have dumbbells\n"
    "{\"route\": \"workout\", \"is_substitution\": true, \"exercise_name\": null, \"muscle_groups\": [\"chest\"], \"include_equipment\": [], \"exclude_equipment\": [\"dumbbells\"]}\n\n"
    "USER: What is hypertrophy?\n"
    "{\"route\": \"knowledge\", \"is_substitution\": false, \"exercise_name\": null, \"muscle_groups\": [], \"include_equipment\": [], \"exclude_equipment\": []}\n\n"
    "HISTORY:\n{history}\n\nUSER: {user}\nJSON:"
)


