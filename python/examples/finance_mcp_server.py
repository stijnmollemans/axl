"""A small MCP server for Belgian bookkeeping tasks, used by the MCP <-> Volmandaat bridge demo.

Built on volmandaat.mcp.McpServer (standard library only). Any MCP client can use it:
    python examples/finance_mcp_server.py        (speaks MCP on stdin/stdout)

Tools:
    vat_number_check  Belgian enterprise/VAT number check digits (97 - first 8 digits mod 97)
    invoice_create    invoice totals with a Belgian VAT rate and a structured communication (OGM)
    ledger_balance    demo balances
Demo data only; not bookkeeping advice.
"""
import itertools
import os
import sys
from decimal import ROUND_HALF_UP, Decimal

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from volmandaat.mcp import McpServer, ToolError  # noqa: E402

_invoice_no = itertools.count(1)
LEDGER = {"550000": 18250.40, "400000": 7340.00, "440000": -2915.75}


def be_enterprise_number_valid(number):
    digits = "".join(c for c in number if c.isdigit())
    if len(digits) == 9:            # old 9-digit form: prefix 0
        digits = "0" + digits
    if len(digits) != 10 or digits[0] not in "01":
        return False, digits
    return 97 - int(digits[:8]) % 97 == int(digits[8:]), digits


def ogm(base10):
    """Belgian structured communication +++XXX/XXXX/XXXXX+++ (check = base mod 97, 0 -> 97)."""
    check = base10 % 97 or 97
    s = f"{base10:010d}{check:02d}"
    return f"+++{s[:3]}/{s[3:7]}/{s[7:]}+++"


def vat_number_check(vat_number):
    ok, digits = be_enterprise_number_valid(vat_number)
    return {"valid": ok, "normalised": f"BE{digits}" if len(digits) == 10 else None}


def invoice_create(customer, amount_eur, vat_pct, vat_number=None, description=""):
    if vat_number is not None and not be_enterprise_number_valid(vat_number)[0]:
        raise ToolError(f"VAT number {vat_number} fails the Belgian check digits")
    net = Decimal(str(amount_eur)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    vat = (net * vat_pct / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    n = next(_invoice_no)
    return {"invoice_no": f"2026-{n:05d}", "customer": customer, "net_eur": float(net),
            "vat_pct": vat_pct, "vat_eur": float(vat), "total_eur": float(net + vat),
            "ogm": ogm(2026_00000 + n)}


def ledger_balance(account):
    if account not in LEDGER:
        raise ToolError(f"unknown account {account}")
    return {"account": account, "balance_eur": LEDGER[account]}


def build():
    srv = McpServer("be-finance-demo", "0.1", instructions="Belgian bookkeeping helpers (demo data).")
    srv.tool("vat_number_check", "Check a Belgian VAT / enterprise number (check digits).",
             {"type": "object", "properties": {"vat_number": {"type": "string", "minLength": 9, "maxLength": 14,
                                                              "description": "e.g. BE0403170701"}},
              "required": ["vat_number"]},
             vat_number_check, annotations={"readOnlyHint": True})
    srv.tool("invoice_create", "Create an invoice: net amount, Belgian VAT rate, structured communication.",
             "{customer: text<1..100>, amount_eur: num<0.01..1000000>, vat_pct: 0|6|12|21, "
             "vat_number?: text<9..14>, description?: text<..200>}",
             invoice_create)
    srv.tool("ledger_balance", "Balance of a general ledger account (Belgian MAR number).",
             {"type": "object", "properties": {"account": {"type": "string", "pattern": "^[0-9]{6}$"}},
              "required": ["account"], "additionalProperties": False},
             ledger_balance, annotations={"readOnlyHint": True})
    return srv


if __name__ == "__main__":
    build().serve_stdio()
