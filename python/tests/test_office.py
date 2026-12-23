"""Office work (intent 0005): the numbers the guides quote, and the command."""
import os
import statistics
import subprocess
import sys
import time

from _office import sample
from volmandaat import message as m
from volmandaat.invoice import example_ubl, read_ubl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_sizes_quoted_in_the_guides():
    """docs/office.md, kantoor.md and bureau.md: an e-invoice of 5.6 kB becomes a record of 0.7 kB."""
    xml = sample()
    record = read_ubl(xml)
    assert len(xml) == 5624
    assert len(m.dump_text(record).encode()) == 690                                  # as a model reads it
    assert len(m.to_binary({"v": 1, "op": "result", "id": 1, "res": record})) == 558   # as it travels


def test_reading_and_checking_is_fast():
    """The guides say: well under a hundredth of a second per invoice."""
    xml, times = sample(), []
    for _ in range(50):
        start = time.perf_counter()
        read_ubl(xml)
        times.append(time.perf_counter() - start)
    assert statistics.median(times) < 0.01
    big = example_ubl(lines=tuple((i + 1, f"Artikel {i}", "1.25", 21) for i in range(400)))
    start = time.perf_counter()
    assert read_ubl(big)["lines"] == 400 and time.perf_counter() - start < 1


def test_the_command_is_listed_and_explains_itself():
    env = dict(os.environ, PYTHONPATH=ROOT)
    top = subprocess.run([sys.executable, "-m", "volmandaat", "--help"], capture_output=True, text=True, env=env, timeout=60)
    assert "volmandaat desk --demo" in top.stdout
    usage = subprocess.run([sys.executable, "-m", "volmandaat", "desk"], capture_output=True, text=True, env=env, timeout=60)
    assert usage.returncode == 2 and "give --demo, or one --peer with --key and --token" in usage.stderr


def test_the_demo_command_prints_one_local_address():
    env = dict(os.environ, PYTHONPATH=ROOT, PYTHONUNBUFFERED="1")
    p = subprocess.Popen([sys.executable, "-m", "volmandaat", "desk", "--demo", "--lang", "nl"], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, env=env)
    try:
        url = p.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:") and url.endswith("/") and len(url.split("/")[3]) == 43
        import urllib.request
        with urllib.request.urlopen(url, timeout=10) as r:   # nosec B310 - the address was just checked to be local
            assert "Volmandaat-bureau" in r.read().decode()
    finally:
        p.kill()
        p.wait()
