SUPPORT_EXTRACTION_PROMPT = (
    "Extract EVERY Q&A pair from the following support text into a JSON array of objects with keys 'question' and 'answer'. "
    "Strict rules: 1) Include all entries, none omitted; 2) Keep answers faithful (no summarization), preserving lists and formatting inline; "
    "3) If the text contains headings or numbering, map each to one Q&A; 4) Output ONLY valid JSON (no markdown, no comments).\n\nTEXT:\n{text}"
)


