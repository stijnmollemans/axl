# Getting started

## The app, without Python

[Download the app](https://stijnmollemans.github.io/axl/#download) for Windows, macOS (Apple silicon)
or Linux. You can try 13 jobs from daily work in it, check a message or your own e-invoices, and copy the
primer. The command `volmandaat` is installed along with it.

We have no paid certificate for the files, so Windows and macOS show a warning at the first start. Read
[what you will see](https://github.com/stijnmollemans/axl/blob/main/app/README.md).

## The demo, with Python

You need Python 3.10 or newer, on Windows, Linux or macOS, ARM or x86.

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo          # --lang nl or --lang fr
```

An owner gives an assistant a right to set a lamp to at most 60 % brightness. The lamp does 40 % and
refuses 90 %. It checks a trial run without carrying it out, and signs a receipt. A stranger who copied the
right is refused. When the owner withdraws the right, the lamp refuses everything. The lamp is simulated.
The keys, the encryption and the checks are real.

## Work on the code

```sh
git clone https://github.com/stijnmollemans/axl
cd axl/python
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

If a message is wrong, `volmandaat check` says why and prints the repair. That also works when a model wrote
the tool call in the format of another protocol.

## Read on

- For developers: the [quickstart](../quickstart.md), with a device, a signed right and an agent
- For people who use an assistant: [first steps](../first-steps.md) ([Nederlands](../eerste-stappen.md), [français](../premiers-pas.md))
