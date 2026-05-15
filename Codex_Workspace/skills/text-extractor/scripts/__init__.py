# text-extractor · 纯文字提取技能
from .extract_text import extract_text
from .pdf_text import extract_pdf_text
from .doc_text import extract_doc_text
from .ppt_text import extract_ppt_text

__all__ = ["extract_text", "extract_pdf_text", "extract_doc_text", "extract_ppt_text"]
