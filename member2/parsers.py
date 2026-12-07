
import io
import re
import warnings
from pathlib import Path

import pymupdf
from docx import Document as WordDocument
from docx.text.paragraph import Paragraph
from langchain_core.documents import Document

from .config import SUPPORTED_EXTENSIONS, MAX_FILE_SIZE


# -------------------------------
# 1. File validation
# -------------------------------

def validate_file(filename, content):

    extension = Path(filename).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError("Unsupported file format.")

    if not content:
        raise ValueError("File is empty.")

    if len(content) > MAX_FILE_SIZE:
        raise ValueError("File exceeds 20 MB.")

    return extension


# -------------------------------
# 2. Section detection
# -------------------------------

def is_heading(line):

    line = line.strip()

    if not line or len(line) > 100:
        return False

    # Detect common numbered section headings
    pattern = r"^(section|chapter|article|part)\s+\w+"

    if re.match(pattern, line, re.IGNORECASE):
        return True

    return False


def split_sections(text, current_section="unknown"):

    sections = []
    buffer = []

    for line in text.splitlines():

        if is_heading(line):

            body = "\n".join(buffer).strip()

            if body:
                sections.append((current_section, body))

            current_section = line.strip()
            buffer = []

        buffer.append(line)

    body = "\n".join(buffer).strip()

    if body:
        sections.append((current_section, body))

    return sections


# -------------------------------
# 3. PDF extraction
# -------------------------------

def parse_pdf(filename, content):

    documents = []
    current_section = "unknown"

    with pymupdf.open(
        stream=content,
        filetype="pdf"
    ) as pdf:

        if pdf.needs_pass:
            raise ValueError("Password-protected PDF.")

        for page_number, page in enumerate(pdf, start=1):

            text = page.get_text("text", sort=True).strip()

            if not text:
                warnings.warn(
                    f"Page {page_number} has no readable text."
                )
                continue

            sections = split_sections(
                text,
                current_section
            )

            for section, body in sections:

                documents.append(
                    Document(
                        page_content=body,
                        metadata={
                            "source": filename,
                            "file_type": "pdf",
                            "page": page_number,
                            "section": section
                        }
                    )
                )

                current_section = section

    return documents


# -------------------------------
# 4. DOCX extraction
# -------------------------------

def parse_docx(filename, content):

    doc = WordDocument(io.BytesIO(content))

    documents = []
    current_section = "unknown"
    buffer = []

    def flush():

        text = "\n".join(buffer).strip()

        if text:
            documents.append(
                Document(
                    page_content=text,
                    metadata={
                        "source": filename,
                        "file_type": "docx",
                        "section": current_section
                    }
                )
            )

        buffer.clear()

    for block in doc.iter_inner_content():

        if isinstance(block, Paragraph):

            text = block.text.strip()

            if not text:
                continue

            style = block.style.name if block.style else ""

            if style.startswith("Heading") or is_heading(text):

                flush()
                current_section = text

            buffer.append(text)

        else:
            # Extract table rows
            for row in block.rows:

                row_text = " | ".join(
                    cell.text.strip()
                    for cell in row.cells
                )

                buffer.append(row_text)

    flush()

    return documents


# -------------------------------
# 5. TXT extraction
# -------------------------------

def parse_txt(filename, content):

    text = content.decode("utf-8-sig")

    documents = []

    for section, body in split_sections(text):

        documents.append(
            Document(
                page_content=body,
                metadata={
                    "source": filename,
                    "file_type": "txt",
                    "section": section
                }
            )
        )

    return documents


# -------------------------------
# 6. Main parser
# -------------------------------

def parse_document(filename, content):

    filename = Path(filename).name

    extension = validate_file(filename, content)

    try:

        if extension == ".pdf":
            documents = parse_pdf(filename, content)

        elif extension == ".docx":
            documents = parse_docx(filename, content)

        else:
            documents = parse_txt(filename, content)

    except Exception as error:

        raise ValueError(
            f"Unable to parse {filename}: {error}"
        ) from error

    if not documents:

        raise ValueError(
            "No readable text found. OCR may be required."
        )

    return documents
