import os
import sys

backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.pipeline.chunking import chunk_text  # noqa: E402


def test_chunk_text_happy_path():
    text = "abcdefghij"
    chunks = chunk_text(text, chunk_size=4, overlap=2)

    assert chunks == ["abcd", "cdef", "efgh", "ghij"]
