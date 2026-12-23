# Volmandaat reference implementation (Python)

Volmandaat is a compact, always-encrypted language (message format AXL/1) between AI agents and
computers, servers, websites and small devices. This package is the reference implementation:
messages, the encrypted channel, signed rights, plans, and the bridges to MCP and A2A.

```sh
pip install -e ".[test]"     # from this folder; Python 3.10 or newer
volmandaat demo                     # a lamp and an assistant on this machine, in plain words (--lang nl|fr)
volmandaat app                      # the same and more in a window (Edge, Chrome, or your own browser)
volmandaat check '{"op":"call","tool":"lamp.set","arguments":{"pct":40}}'   # says what is wrong and repairs it
python -m pytest -q
```

Without installing, `PYTHONPATH=. python -m volmandaat demo` does the same.

- Start here: [quickstart for developers](https://github.com/stijnmollemans/volmandaat/blob/main/docs/quickstart.md)
- For people who use an assistant: [first steps](https://github.com/stijnmollemans/volmandaat/blob/main/docs/first-steps.md)
- Specification: [SPEC.md](https://github.com/stijnmollemans/volmandaat/blob/main/SPEC.md)
- Website: https://stijnmollemans.github.io/volmandaat/

Experimental. Internal AI-assisted audits only, no independent external audit: do not use it for
anything safety-critical. Use at your own risk, see the
[disclaimer](https://github.com/stijnmollemans/volmandaat/blob/main/DISCLAIMER.md).

Volmandaat was conceived by Stijn Mollemans. Code under Apache 2.0 (keep the NOTICE).
