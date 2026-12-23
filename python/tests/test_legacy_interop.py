"""volmandaat/car.py and volmandaat/legacy.py against emulators written by other people.

The scenarios use this repository's own stand-ins. Here the same adapters talk to two
independent programs from PyPI, so a mistake shared by adapter and stand-in would show:

    ELM327-emulator   an ELM327 OBD-II adapter with a car behind it (its "car" scenario was
                      recorded from a Toyota Auris Hybrid), over TCP like a Wi-Fi adapter
    pymodbus          a Modbus server with RTU framing, over TCP like a serial-to-Ethernet box

Both are test dependencies only (pip install ELM327-emulator pymodbus); the tests are skipped
when they are missing, except in the workflow job "legacy-interop" (.github/workflows/python.yml),
which sets AXL_REQUIRE_LEGACY so that a missing emulator fails instead of skipping.
"""
import asyncio
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

from volmandaat.bridge import ToolHost
from volmandaat.car import PROTOCOLS, Elm327, SocketPort, add_car_tools
from volmandaat.legacy import LegacyError, ModbusRtu, add_modbus_tools
from volmandaat.token import Signer, issue

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples"))
from scenarios import Wire, cap_of, denied, ok  # noqa: E402


REQUIRED = bool(os.environ.get("AXL_REQUIRE_LEGACY"))


def _need(module):
    if REQUIRED:
        __import__(module)
    else:
        pytest.importorskip(module, reason=f"needs {module} (a test dependency)")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _connect(port, wait=20.0):
    deadline = time.monotonic() + wait
    while True:
        try:
            return socket.create_connection(("127.0.0.1", port), timeout=5)
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)


@pytest.fixture(scope="module")
def emulated_car(tmp_path_factory):
    _need("elm")
    port, out = _free_port(), tmp_path_factory.mktemp("elm") / "batch.txt"
    proc = subprocess.Popen([sys.executable, "-m", "elm", "-n", str(port), "-s", "car", "-b", str(out)],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            cwd=str(out.parent))
    try:
        sock = _connect(port)
        yield Elm327(SocketPort(sock, timeout=2), timeout=15)
        sock.close()
    finally:
        proc.terminate()
        proc.wait(10)


def test_dashboard_of_an_emulated_toyota(emulated_car):
    elm = emulated_car.start()
    assert elm.adapter.startswith("ELM327")
    assert PROTOCOLS[elm.protocol].startswith("ISO 15765-4 CAN")
    owner, box, agent, garage = Signer(), Signer(), Signer(), Signer()
    host = add_car_tools(ToolHost(box, owner.public, name="car"), elm)
    exp = int(time.time()) + 600
    read = cap_of(issue(owner, agent.public, "car.read.*", ["call"], exp, rsc=box.public))
    vin = cap_of(issue(owner, agent.public, "car.id.*", ["call"], exp, rsc=box.public))
    service = cap_of(issue(owner, garage.public, "car.service.*", ["call"], exp, rsc=box.public))
    w = Wire(host, agent.public)
    r = w.call("axl.plan", {"steps": [{"to": "car.read.dashboard", "as": "d"}, {"to": "car.read.faults", "as": "f"}],
                            "return": {"dash": "@d", "faults": "@f"}}, read)
    assert ok(r), r
    dash = r["res"]["dash"]
    assert 0 <= dash["speed_kmh"] <= 255 and 0 <= dash["rpm"] <= 16383.75
    assert -40 <= dash["coolant_c"] <= 215 and 0 <= dash["fuel_pct"] <= 100 and 9 <= dash["battery_v"] <= 16
    assert dash["warning_lamp"] is False and dash["fault_count"] == 0
    assert r["res"]["faults"] == {"stored": [], "pending": []}
    # the emulator answers the odometer question (01 A6) with service byte 0x61 instead of 0x41,
    # and does not list A6 as supported: the adapter reports null, it does not decode that answer
    assert dash["odometer_km"] is None
    assert denied(w.call("car.id.vin", {}, read), "not allowed")
    r_vin = w.call("car.id.vin", {}, vin)
    assert ok(r_vin) and len(r_vin["res"]["vin"]) == 17
    # the emulated car is driving: erasing its fault memory is refused by the adapter
    assert dash["speed_kmh"] > 0
    r_clear = Wire(host, garage.public).call("car.service.clear_faults", {}, service)
    assert r_clear["op"] == "error" and "standing still" in r_clear["err"]["msg"]


@pytest.fixture(scope="module")
def modbus_server():
    _need("pymodbus")
    from pymodbus import FramerType
    from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
    from pymodbus.server import ModbusTcpServer

    port, loop, box = _free_port(), asyncio.new_event_loop(), {}
    # pymodbus numbers its data blocks from 1: register 0 on the wire is the first value given here
    device = ModbusDeviceContext(ir=ModbusSequentialDataBlock(1, [38, 0xFFC4, 0, 41250]),
                                 hr=ModbusSequentialDataBlock(11, [40, 80]))
    context = ModbusServerContext(devices={7: device}, single=False)

    async def serve():
        box["server"] = ModbusTcpServer(context, framer=FramerType.RTU, address=("127.0.0.1", port))
        await box["server"].serve_forever()

    thread = threading.Thread(target=lambda: loop.run_until_complete(serve()), daemon=True)
    thread.start()
    sock = _connect(port)
    yield ModbusRtu(SocketPort(sock, timeout=1), unit=7, timeout=5)
    sock.close()
    asyncio.run_coroutine_threadsafe(box["server"].shutdown(), loop).result(10)


def test_modbus_rtu_against_pymodbus(modbus_server):
    bus = modbus_server
    assert bus.read(0, 4, "input") == [38, 0xFFC4, 0, 41250]
    assert bus.read(10, 2) == [40, 80]
    bus.write(10, 30)
    assert bus.read(10, 1) == [30]
    with pytest.raises(LegacyError, match="illegal data address"):
        bus.read(500, 1)
    owner, adapter, agent = Signer(), Signer(), Signer()
    host = add_modbus_tools(ToolHost(adapter, owner.public), bus, {
        "room_c": {"addr": 0, "table": "input", "scale": 0.1, "signed": True},
        "evaporator_c": {"addr": 1, "table": "input", "scale": 0.1, "signed": True},
        "setpoint_c": {"addr": 10, "scale": 0.1, "signed": True, "min": -2, "max": 8}}, prefix="cold")
    cap = cap_of(issue(owner, agent.public, "cold.*", ["call"], int(time.time()) + 600, lim={"value": [1, 5]},
                       rsc=adapter.public))
    w = Wire(host, agent.public)
    r = w.call("cold.read", {}, cap)
    assert ok(r) and r["res"] == {"room_c": 3.8, "evaporator_c": -6.0, "setpoint_c": 3.0}
    before = bus.frames
    assert denied(w.call("cold.set.setpoint_c", {"value": 7.0}, cap), "outside [1, 5]") and bus.frames == before
    assert ok(w.call("cold.set.setpoint_c", {"value": 4.5}, cap)) and bus.read(10, 1) == [45]
