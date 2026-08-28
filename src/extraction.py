"""Text extraction from uploaded document files (PDF, TXT)."""

import io
import os


def extract_text(uploaded_file) -> str:
    """Extract plain text from a Streamlit-style uploaded file.

    uploaded_file is a Streamlit UploadedFile-like object: it has .name
    (filename with extension) and .read() (returns bytes), and behaves like
    a BytesIO stream — we seek(0) before reading in case it was already
    read elsewhere.

    Dispatch on file extension:
      - .pdf -> extract via pypdf (PdfReader), concatenate page text
      - .txt -> decode bytes as UTF-8 (fall back to latin-1 if UTF-8 fails)

    Raises:
        ValueError: for an unsupported extension, empty/whitespace-only
            extracted text, or any underlying parse failure (the original
            exception's message is wrapped, never propagated raw).
    """
    filename = getattr(uploaded_file, "name", "") or ""
    _, ext = os.path.splitext(filename)
    ext = ext.lower()

    try:
        uploaded_file.seek(0)
    except Exception:
        pass

    try:
        data = uploaded_file.read()
    except Exception as e:
        raise ValueError(f"Could not read uploaded file '{filename}': {e}") from e

    if ext == ".pdf":
        text = _extract_pdf_text(data, filename)
    elif ext == ".txt":
        text = _decode_text(data, filename)
    else:
        raise ValueError(
            f"Unsupported file type '{ext or filename}'. "
            "Only .pdf and .txt files are supported."
        )

    if not text or not text.strip():
        raise ValueError(
            f"No extractable text found in '{filename}'. The file may be "
            "empty, image-based (scanned PDF with no text layer), or corrupted."
        )

    return text


def _extract_pdf_text(data: bytes, filename: str) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages_text = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            pages_text.append(page_text)
        return "\n\n".join(pages_text)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(
            f"Failed to extract text from PDF '{filename}': {e}"
        ) from e


def _decode_text(data: bytes, filename: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("latin-1")
        except Exception as e:
            raise ValueError(
                f"Failed to decode text file '{filename}': {e}"
            ) from e
