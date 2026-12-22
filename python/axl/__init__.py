"""AXL reference implementation (experimental).

AXL was conceived by Stijn Mollemans. See NOTICE.
"""
from .message import to_binary, from_binary, parse_text, dump_text, validate, AXLError

__version__ = "1.0.0rc1"


def primer():
    """The primer: the text to paste into a language model's system prompt so it speaks AXL."""
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "primer.txt"), encoding="utf-8") as f:
        return f.read()
