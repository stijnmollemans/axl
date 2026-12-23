"""Draw the benchmark charts as small, dependency-free SVG files from bench/results.json.

    python bench/charts.py            -> docs/img/*.svg and site/img/*.svg

Each chart compares one measure; Volmandaat is the blue bar, the alternatives are gray. Every bar has
its value printed and a hover title. Colours follow the light/dark setting of the viewer.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import json
import os
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")

STYLE = """<style>
.t{font:600 15px system-ui,-apple-system,'Segoe UI',sans-serif;fill:#191919}
.s{font:12.5px system-ui,-apple-system,'Segoe UI',sans-serif;fill:#666}
.l{font:13px system-ui,-apple-system,'Segoe UI',sans-serif;fill:#191919}
.v{font:600 13px ui-monospace,'SF Mono',Menlo,Consolas,monospace;fill:#191919}
.axl{fill:#257de0}.oth{fill:#b8b8b8}.ax{stroke:#d6d6d6;stroke-width:1}
@media (prefers-color-scheme:dark){.t,.l,.v{fill:#efefef}.s{fill:#9c9c9c}.axl{fill:#338ced}.oth{fill:#5e5e5e}.ax{stroke:#3a3a3a}}
</style>"""


def fmt(v, unit):
    if unit == "s":
        return f"{v:,.1f} s"
    return f"{int(round(v)):,}" + (f" {unit}" if unit else "")


def bar_chart(title, subtitle, rows, unit, note=None, width=720):
    """rows: [(label, value, is_axl)]"""
    lab_w, pad, row_h, top = 260, 16, 40, 64
    plot_w = width - lab_w - pad - 160
    vmax = max(v for _, v, _ in rows)
    h = top + row_h * len(rows) + (34 if note else 14)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {h}" width="{width}" height="{h}" '
           f'role="img" aria-label="{escape(title)}">', STYLE,
           f'<text class="t" x="{pad}" y="24">{escape(title)}</text>',
           f'<text class="s" x="{pad}" y="44">{escape(subtitle)}</text>',
           f'<line class="ax" x1="{lab_w}" x2="{lab_w}" y1="{top - 6}" y2="{top + row_h * len(rows) - 6}"/>']
    base = next((v for _, v, a in rows if not a), None)
    for i, (label, v, is_axl) in enumerate(rows):
        y = top + i * row_h
        w = max(3.0, plot_w * v / vmax)
        cls = "axl" if is_axl else "oth"
        txt = fmt(v, unit)
        if is_axl and base:
            txt += f"  (−{(1 - v / base) * 100:.0f}%)" if v < base else ""
        out.append(f'<g><title>{escape(label)}: {escape(fmt(v, unit))}</title>'
                   f'<text class="l" x="{lab_w - 10}" y="{y + 17}" text-anchor="end">{escape(label)}</text>'
                   f'<rect class="{cls}" x="{lab_w}" y="{y + 2}" width="{w:.1f}" height="22" rx="4"/>'
                   f'<text class="v" x="{lab_w + w + 8:.1f}" y="{y + 18}">{escape(txt)}</text></g>')
    if note:
        out.append(f'<text class="s" x="{pad}" y="{h - 12}">{escape(note)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def charts(r):
    wf, cat, wire, hs, ac = r["workflow"], r["catalog"], r["wire"]["invoice"], r["handshake"], r["acoustic"]
    a = r["assumptions"]
    yield "tokens-workflow", bar_chart(
        "Tokens the AI reads to book 50 invoices",
        "Input tokens over the whole task (lower is better). Same 20 tools, same task.",
        [("MCP, all calls of a stage at once", wf["mcp_parallel"]["input_tokens"], False),
         ("Volmandaat plan (one message)", wf["axl_plan"]["input_tokens"], True)], "",
        note=f"One call per turn, as many agents work today, costs {wf['mcp_sequential']['input_tokens']:,} input tokens.")
    yield "time-workflow", bar_chart(
        "Time to book 50 invoices (estimate)",
        "Seconds of model time; 101 tool calls are made in every case. % = saving vs the top bar.",
        [("MCP, one call per turn", wf["mcp_sequential"]["est_seconds"], False),
         ("MCP, calls per stage in parallel", wf["mcp_parallel"]["est_seconds"], False),
         ("Volmandaat plan", wf["axl_plan"]["est_seconds"], True)], "s",
        note=f"Assumes {a['output_tokens_per_s']} tokens/s writing, {a['input_tokens_per_s']:,} tokens/s reading, "
             f"{a['turn_overhead_s']} s per model turn. Change them in bench/run.py.")
    yield "tokens-catalog", bar_chart(
        f"Tokens to show {cat['tools']} bookkeeping tools to the AI",
        "Read before every task (lower is better). % = saving vs the top bar.",
        [("MCP tool list (JSON Schema)", cat["mcp_json_tokens"], False),
         ("Volmandaat model view (one line per tool)", cat["axl_model_view_tokens"], True),
         (f"Volmandaat, token scoped to inv.* ({cat['axl_scoped_tools']} tools)", cat["axl_scoped_tokens"], True)], "")
    yield "bytes-call", bar_chart(
        "Bytes on the wire for one invoice booking",
        "Request + answer, encrypted (lower is better).",
        [("MCP over HTTP/1.1 + TLS", wire["mcp_roundtrip_http_tls"], False),
         ("MCP JSON body + TLS only", wire["mcp_roundtrip_body_tls"], False),
         ("Volmandaat over TCP + Noise", wire["axl_roundtrip_tcp"], True)], "B",
        note="HTTP/2 header compression narrows the HTTP gap on long connections; the body gap stays.")
    yield "bytes-handshake", bar_chart(
        "Bytes to open a secure, authenticated channel",
        "Measured handshakes (lower is better).",
        [("TLS 1.3 + TCP (2 round trips)", hs["tls13"]["bytes"], False),
         ("Volmandaat Noise IK + hello (1 round trip)", hs["axl_ik_hello"]["bytes"], True)], "B",
        note="TLS measured with a small 2-certificate ECDSA chain; it authenticates only the server, Volmandaat both sides.")
    sec = r.get("security")
    if sec and len(sec) == 3:
        yield "bytes-security", bar_chart(
            "Bytes to open a channel in each security mode",
            "XX handshake and both proofs of identity, once per connection (lower is better).",
            [("Classic: X25519", sec["classic"]["channel_bytes"], True),
             ("Hybrid: X25519, ML-KEM-768", sec["hybrid"]["channel_bytes"], True),
             ("Post-quantum: ML-KEM-1024", sec["pq"]["channel_bytes"], True)], "B",
            note="Messages after the handshake are the same size in all three modes.")
    yield "sound", bar_chart(
        "Seconds to send one sensor request over sound",
        f"At {a['ggwave_bytes_per_s']} bytes/s (ggwave), lower is better.",
        [("MCP JSON, no encryption", ac["mcp_seconds"], False),
         ("Volmandaat, encrypted datagram", ac["axl_seconds"], True)], "s")


def main():
    with open(os.path.join(HERE, "results.json")) as f:
        r = json.load(f)
    for d in ("docs/img", "site/img"):
        os.makedirs(os.path.join(ROOT, d), exist_ok=True)
    for name, svg in charts(r):
        for d in ("docs/img", "site/img"):
            with open(os.path.join(ROOT, d, name + ".svg"), "w", encoding="utf-8") as f:
                f.write(svg)
        print("wrote", name)


if __name__ == "__main__":
    main()
