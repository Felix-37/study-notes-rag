"""Extract PDF text in a process of its own: PDF on stdin, JSON pages on stdout.

A few KB of PDF can expand into gigabytes of memory or minutes of work inside pypdf, and
a thread cannot be stopped from outside. A process can. It is started by
text_extraction.py, without the server's environment, so it never holds a key.
"""

import io
import json
import sys

from pypdf import PdfReader

TOO_COMPLEX = 3
UNREADABLE = 4
MEMORY_LIMIT_BYTES = 1024**3


def main() -> None:
    max_pages, max_chars = int(sys.argv[1]), int(sys.argv[2])
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))

    drawn_chars = 0

    def stop_when_too_long(operator, operands, _cm, _tm) -> None:
        nonlocal drawn_chars
        if operator in (b"Tj", b"TJ", b"'", b'"') and operands:
            shown = operands[-1]
            parts = shown if isinstance(shown, list) else [shown]
            drawn_chars += sum(len(part) for part in parts if isinstance(part, (str, bytes)))
            if drawn_chars > max_chars:
                # SystemExit on purpose: pypdf swallows any Exception raised inside a form
                # and would return the page with text missing.
                sys.exit(TOO_COMPLEX)

    try:
        reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
        if reader.is_encrypted:
            sys.exit(UNREADABLE)
        if len(reader.pages) > max_pages:
            sys.exit(TOO_COMPLEX)
        pages = []
        for page in reader.pages:
            pages.append(page.extract_text(visitor_operand_before=stop_when_too_long) or "")
            if sum(map(len, pages)) > max_chars:
                sys.exit(TOO_COMPLEX)
        output = json.dumps(pages)  # ASCII only, so the console encoding does not matter
    except MemoryError:
        sys.exit(TOO_COMPLEX)
    except Exception:  # pypdf raises many unrelated types on damaged files
        sys.exit(UNREADABLE)
    print(output)


if __name__ == "__main__":
    main()
