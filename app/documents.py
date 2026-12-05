from pathlib import Path
import fitz
from docx import Document as DocxDocument

def extract_chunks(path: Path, extension: str, chunk_size: int = 900, overlap: int = 120):
    pages = []
    if extension == ".pdf":
        with fitz.open(path) as pdf:
            for i, page in enumerate(pdf):
                text = page.get_text("text").strip()
                if text:
                    pages.append((i + 1, text))
    elif extension == ".docx":
        doc = DocxDocument(path)
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        if text:
            pages.append((1, text))
    elif extension == ".doc":
        raise ValueError("Legacy .doc files are not supported yet. Please convert the file to .docx.")
    else:
        raise ValueError("Only PDF and DOCX files are supported.")
    chunks = []
    for page_no, text in pages:
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            piece = text[start:end].strip()
            if piece:
                chunks.append({"page": page_no, "text": piece})
            if end >= len(text):
                break
            start = max(0, end - overlap)
    return chunks
