import os
from pathlib import Path
from typing import List, Dict, Any, Iterable

from weaviate.classes.config import Property, DataType, Configure


KNOWLEDGE_COLLECTION = "Knowledge"


def ensure_knowledge_collection(client) -> None:
    if client.collections.exists(KNOWLEDGE_COLLECTION):
        return
    client.collections.create(
        name=KNOWLEDGE_COLLECTION,
        description="General training knowledge (books, articles) as chunked text.",
        properties=[
            Property(name="title", data_type=DataType.TEXT),
            Property(name="author", data_type=DataType.TEXT),
            Property(name="source", data_type=DataType.TEXT),
            Property(name="page", data_type=DataType.INT),
            Property(name="text", data_type=DataType.TEXT),
            Property(name="tags", data_type=DataType.TEXT_ARRAY),
        ],
        vectorizer_config=Configure.Vectorizer.text2vec_openai(),
        inverted_index_config=Configure.inverted_index(),
    )


def _read_pdf_text(pdf_path: str) -> List[Dict[str, Any]]:
    """Return a list of {page:int, text:str}. Tries PyMuPDF -> pdfminer.six -> PyPDF2."""
    pages: List[Dict[str, Any]] = []
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(pdf_path)
        for i, page in enumerate(doc):
            txt = page.get_text("text") or ""
            pages.append({"page": i + 1, "text": txt})
        doc.close()
        return pages
    except Exception:
        pass
    try:
        # pdfminer.six
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LTTextContainer
        i = 0
        for page_layout in extract_pages(pdf_path):
            i += 1
            buf: List[str] = []
            for element in page_layout:
                if isinstance(element, LTTextContainer):
                    buf.append(element.get_text())
            pages.append({"page": i, "text": "".join(buf)})
        return pages
    except Exception:
        pass
    try:
        import PyPDF2
        with open(pdf_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for i, page in enumerate(reader.pages):
                txt = page.extract_text() or ""
                pages.append({"page": i + 1, "text": txt})
        return pages
    except Exception:
        pass
    return pages


def _chunk_text(text: str, chunk_size: int = 1200, overlap: int = 150) -> List[str]:
    text = (text or "").strip()
    if not text:
        return []
    chunks: List[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + chunk_size)
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def _iter_files(root: Path) -> Iterable[Path]:
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".pdf", ".txt"}:
            yield p


def ingest_knowledge_from_path(client, path: str, default_title: str | None = None, default_author: str | None = None, tags: List[str] | None = None) -> int:
    ensure_knowledge_collection(client)
    root = Path(path)
    if root.is_file():
        files = [root]
    else:
        files = list(_iter_files(root))
    coll = client.collections.get(KNOWLEDGE_COLLECTION)
    inserted = 0
    for fp in files:
        title = default_title or fp.stem
        author = default_author or ""
        source = str(fp)
        if fp.suffix.lower() == ".pdf":
            pages = _read_pdf_text(str(fp))
            for page in pages:
                page_no = int(page.get("page") or 0)
                text = str(page.get("text") or "")
                for ch in _chunk_text(text):
                    body = {
                        "title": title,
                        "author": author,
                        "source": source,
                        "page": page_no,
                        "text": ch,
                        "tags": tags or [],
                    }
                    try:
                        coll.data.insert(body)
                        inserted += 1
                    except Exception:
                        pass
        elif fp.suffix.lower() == ".txt":
            text = fp.read_text(encoding="utf-8", errors="ignore")
            for ch in _chunk_text(text):
                body = {
                    "title": title,
                    "author": author,
                    "source": source,
                    "page": 0,
                    "text": ch,
                    "tags": tags or [],
                }
                try:
                    coll.data.insert(body)
                    inserted += 1
                except Exception:
                    pass
    return inserted


def search_knowledge(client, query: str, k: int = 4) -> List[Dict[str, Any]]:
    if not client.collections.exists(KNOWLEDGE_COLLECTION):
        return []
    coll = client.collections.get(KNOWLEDGE_COLLECTION)
    try:
        res = coll.query.hybrid(query=query, limit=k, return_properties=["title", "author", "source", "page", "text", "tags"], alpha=0.7)
    except Exception:
        res = coll.query.bm25(query=query, limit=k, return_properties=["title", "author", "source", "page", "text", "tags"])
    hits: List[Dict[str, Any]] = []
    for o in res.objects or []:
        hits.append(dict(o.properties or {}))
    return hits


