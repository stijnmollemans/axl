# Getting started

Requirements: Python 3.10 or newer, on Windows, Linux or macOS, ARM or x86.

```sh
git clone https://github.com/stijnmollemans/axl
cd axl/python
pip install cryptography pytest noiseprotocol==0.3.1
PYTHONPATH=. python -m pytest -q        # Windows PowerShell: $env:PYTHONPATH="."
PYTHONPATH=. python examples/lamp_demo.py
```

The demo starts a lamp and an agent on your machine. The agent opens an encrypted Noise IK channel
over UDP, both sides prove their identity, and the agent switches the lamp with a capability token
that allows at most 60 % brightness. A request for 90 % is refused.

## Your first message

```python
from axl import to_binary, from_binary
msg = {"v": 1, "op": "call", "id": 7, "to": "temp", "args": {}}
wire = to_binary(msg)        # 15 bytes
assert from_binary(wire) == msg
```
