"""Bounded PDF text extraction in a separate, short-lived local process."""

import io
import json
import logging
import sys


def read():
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (12, 12))
    logging.disable(logging.CRITICAL)
    from pypdf import PdfReader

    def offline(event, _):
        if event.startswith(("socket.", "subprocess.")):
            raise PermissionError

    sys.addaudithook(offline)
    raw = sys.stdin.buffer.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024 or not raw.startswith(b"%PDF-"):
        raise ValueError
    document = PdfReader(io.BytesIO(raw), strict=False)
    if document.is_encrypted or len(document.pages) > 120:
        raise ValueError
    pages = []
    size = 0
    for page in document.pages:
        text = page.extract_text() or ""
        size += len(text)
        if size > 320_000:
            raise ValueError
        pages.append(text)
    print(json.dumps(pages, ensure_ascii=True))


if __name__ == "__main__":
    try:
        read()
    except Exception:
        sys.exit(1)
