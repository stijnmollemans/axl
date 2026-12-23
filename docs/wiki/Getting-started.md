# Getting started

## The app, without Python

[Download the app](https://stijnmollemans.github.io/volmandaat/#download) for Windows, macOS (Apple silicon)
or Linux. It installs a window with 13 jobs from daily work to try, a checker for messages
and your own e-invoices, the primer, and the command `volmandaat`. The files are not signed with a paid certificate, so Windows and macOS warn at the first
start: [what to expect](https://github.com/stijnmollemans/volmandaat/blob/main/app/README.md).

## See it work, with Python

Requirements: Python 3.10 or newer, on Windows, Linux or macOS, ARM or x86.

```sh
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo          # --lang nl or --lang fr
```

The demo plays one story over a real encrypted channel on your machine: an owner gives an
assistant a right on a lamp, up to 60 % brightness. The lamp carries out 40 %, refuses 90 %,
checks a trial run without running it, signs a receipt, refuses a stranger who copied the right,
and refuses everything once the right is withdrawn. The lamp is a stand-in; the keys, the
encryption and the checks are real.

## Work on it

```sh
git clone https://github.com/stijnmollemans/volmandaat
cd volmandaat/python
pip install -e ".[test]"
python -m pytest -q
python examples/quickstart.py
```

## Your first message

```sh
volmandaat check   '{"v":1,"op":"call","id":7,"to":"temp","args":{}}'    # valid Volmandaat, 15 bytes in binary form
volmandaat encode  '{"v":1,"op":"call","id":7,"to":"temp","args":{}}'    # the bytes, as hex
volmandaat explain '{"v":1,"op":"call","id":7,"to":"temp","args":{}}'    # Call temp (#7).
```

```python
from volmandaat import to_binary, from_binary
msg = {"v": 1, "op": "call", "id": 7, "to": "temp", "args": {}}
wire = to_binary(msg)        # 15 bytes
assert from_binary(wire) == msg
```

`volmandaat check` also says what is wrong with a message and prints the repair, for example when a
model writes a tool call in the format of another protocol.

## Read on

- For developers: [quickstart](../quickstart.md), with a device, a signed right and an agent
- For people who use an assistant: [first steps](../first-steps.md) ([Nederlands](../eerste-stappen.md), [français](../premiers-pas.md))
