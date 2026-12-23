"""Volmandaat reference implementation (experimental).

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
from .message import to_binary, from_binary, parse_text, dump_text, validate, VolmandaatError

__version__ = "1.0.0"


def primer():
    """The primer: the text to paste into a language model's system prompt so it speaks Volmandaat."""
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "primer.txt"), encoding="utf-8") as f:
        return f.read()


def primer_chat():
    """The primer and fourteen example turns as a list of chat messages ({"role", "content"}). Put it
    before the first question of a small model: it follows examples better than rules (docs/models.md)."""
    import json
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "primer_examples.json"), encoding="utf-8") as f:
        turns = json.load(f)
    return [{"role": "system", "content": primer()}] + [
        {"role": role, "content": turn[role]} for turn in turns for role in ("user", "assistant")]
