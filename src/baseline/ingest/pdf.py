from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError


@dataclass(frozen=True)
class PDFMaterial:
    title: str | None
    text: str
    links: tuple[str, ...]


def read_pdf(data: bytes) -> PDFMaterial:
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("PDF 需要密码。请提供可读取的副本。")
        pages = []
        links = []
        for page in reader.pages:
            if text := (page.extract_text() or "").strip():
                pages.append(text)
            for annotation in page.annotations or ():
                action = annotation.get_object().get("/A")
                uri = action.get_object().get("/URI") if action else None
                if isinstance(uri, str) and uri.startswith(("http://", "https://")):
                    links.append(uri)
        title = reader.metadata.title if reader.metadata else None
    except PdfReadError as error:
        raise ValueError("无法读取 PDF 文件。") from error
    return PDFMaterial(title, "\n\n".join(pages), tuple(dict.fromkeys(links)))
