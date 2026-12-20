# Getting started

Requirements: Python 3.10 or newer, on Windows, Linux or macOS, ARM or x86.

## See it work

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m axl demo          # --lang nl or --lang fr
```

The demo plays one story over a real encrypted channel on your machine: an owner gives an
assistant a right on a lamp, up to 60 % brightness. The lamp carries out 40 %, refuses 90 %,
checks a trial run without running it, signs a receipt, refuses a stranger who copied the right,
and refuses everything once the right is withdrawn. The lamp is a stand-in; the keys, the
encryption and the checks are real.

## Work on it

```sh
git clone https://github.com/stijnmollemans/axl
cd axl/python
pip install -e ".[test]"
python -m pytest -q
python examples/quickstart.py
```

## Your first message

```sh
axl check   '{"v":1,"op":"call","id":7,"to":"temp","args":{}}'    # valid AXL, 15 bytes in binary form
axl encode  '{"v":1,"op":"call","id":7,"to":"temp","args":{}}'    # the bytes, as hex
axl explain '{"v":1,"op":"call","id":7,"to":"temp","args":{}}'    # Call temp (#7).
```

```python
from axl import to_binary, from_binary
msg = {"v": 1, "op": "call", "id": 7, "to": "temp", "args": {}}
wire = to_binary(msg)        # 15 bytes
assert from_binary(wire) == msg
```

`axl check` also says what is wrong with a message and prints the repair, for example when a
model writes a tool call in the format of another protocol.

## Read on

- For developers: [quickstart](../quickstart.md), with a device, a signed right and an agent
- For people who use an assistant: [first steps](../first-steps.md) ([Nederlands](../eerste-stappen.md), [français](../premiers-pas.md))
