"""统一文档解析：docx / pdf / xlsx / md / txt → 块列表。"""

from pathlib import Path

from .docxio import Para, Table, parse_docx
from .xlsxio import read_sheets

SUPPORTED_EXT = (".docx", ".pdf", ".xlsx", ".md", ".txt")


def parse_document(path) -> list:
    path = Path(path)
    ext = path.suffix.lower()

    if ext == ".docx":
        return parse_docx(path)

    if ext in (".md", ".txt"):
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return [Para(text=line.strip()) for line in lines if line.strip()]

    if ext == ".pdf":
        return _parse_pdf(path)

    if ext == ".xlsx":
        blocks = []
        for name, rows in read_sheets(path).items():
            blocks.append(Para(text=f"# {name}"))
            blocks.append(Table(rows=rows))
        return blocks

    raise ValueError(f"不支持的文档格式：{ext}")


def _parse_pdf(path) -> list:
    """解析 PDF：优先 pdfplumber 提取表格，失败或未安装时回退 pypdf 纯文本。"""
    try:
        import pdfplumber
    except Exception:
        pdfplumber = None

    if pdfplumber is not None:
        try:
            blocks = []
            with pdfplumber.open(str(path)) as pdf:
                for page in pdf.pages:
                    text = page.extract_text() or ""
                    for line in text.splitlines():
                        if line.strip():
                            blocks.append(Para(text=line.strip()))
                    for tbl in page.extract_tables() or []:
                        rows = [[(c or "").strip() for c in row] for row in tbl if row]
                        if rows:
                            blocks.append(Table(rows=rows))
            return blocks
        except Exception:
            pass

    from pypdf import PdfReader

    reader = PdfReader(str(path))
    blocks = []
    for page in reader.pages:
        text = page.extract_text() or ""
        for line in text.splitlines():
            if line.strip():
                blocks.append(Para(text=line.strip()))
    return blocks
