"""AXL reference implementation (experimental).

AXL was conceived by Stijn Mollemans. See NOTICE.
"""
from .message import to_binary, from_binary, parse_text, dump_text, validate, AXLError

__version__ = "0.5.0"
