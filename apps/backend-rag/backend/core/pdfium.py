"""The one lock of PDFium: it is not thread-safe, even across documents.

Hold it until the document is closed: ``with RENDER_LOCK, pypdfium2.PdfDocument(data) as pdf``.
"""

from threading import Lock

RENDER_LOCK = Lock()
