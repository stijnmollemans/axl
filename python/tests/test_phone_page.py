"""The page of the telephone (site/phone) does the same sums as phone.py. Runs its script in Node, when that is there."""
import json
import os
import re
import shutil
import subprocess

import pytest
from _phone import SoftPhone

from volmandaat import phone as ph

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "..", "..", "site", "phone")

RUN = """
const fs = require("fs"), vm = require("vm"), a = JSON.parse(fs.readFileSync(0, "utf8"));
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8") + ";globalThis.P = {Line, exchange, linkMessage, challenge, unb64, b64, sha256, hex, utf8, T};");
(async () => {
  const l = await P.Line.of(P.unb64(a.key)), opened = []; for (const p of a.down) opened.push(await l.open(p));
  const half = await P.exchange(P.unb64(a.point)), spki = P.unb64(a.spki), id = P.unb64(a.id), mine = await P.Line.of(half.key);
  console.log(JSON.stringify({opened, up: await l.seal(a.value), topics: l.topics, topic: half.topic, link: await P.linkMessage(half, spki, id, "Android"),
    code: await mine.code(spki, id), challenge: P.b64(await P.challenge(a.text)), digest: P.hex(await P.sha256(P.utf8(a.text))), words: P.T}));
})();
"""


def read(name):
    with open(os.path.join(PAGE, name), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def node():
    program = shutil.which("node")
    if not program or int(re.match(r"v(\d+)", subprocess.run([program, "--version"], capture_output=True, text=True).stdout)[1]) < 20:
        pytest.skip("no Node 20 here")
    link, soft, key = ph.Linking(0), SoftPhone(), os.urandom(32)
    line, value, text = ph.Line(key), {"k": "state", "text": "é€" * 3000}, '{"name":"Café","t":1}'
    said = {"key": ph._b64(key), "down": line.seal("down", value) + ["1.x", line.seal("up", value)[0]], "value": value, "point": ph._b64(link.point),
            "spki": ph._b64(soft.spki), "id": ph._b64(soft.credential), "text": text}
    r = subprocess.run([program, "-e", RUN, os.path.join(PAGE, "phone.js")], input=json.dumps(said), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return link, soft, line, value, text, json.loads(r.stdout)


def test_the_page_and_the_computer_agree(node):
    link, soft, line, value, text, r = node
    n = len(line.seal("down", value))
    assert n > 1 and r["opened"] == [None] * (n - 1) + [value, None, None]
    assert [line.open("up", p) for p in r["up"]] == [None] * (n - 1) + [value]
    assert r["topics"] == line.topics and r["topic"] == link.topic
    assert link.hear(r["link"]) and link.found[0]["name"] == "Android"
    assert link.match(r["code"]) == link.found[0]
    assert r["challenge"] == ph._b64(ph.challenge(text)) and r["digest"] == ph.digest(text)


def test_the_page_says_the_same_in_three_languages(node):
    words = node[-1]["words"]
    assert set(words) == {"en", "nl", "fr"} == set(ph.RING)
    for lang in ("nl", "fr"):
        assert set(words[lang]) == set(words["en"])
        for k, v in words["en"].items():
            assert sorted(re.findall(r"\{\w+\}", v)) == sorted(re.findall(r"\{\w+\}", words[lang][k])), k


def test_the_page_may_only_talk_to_the_message_service():
    html, js = read("index.html"), read("phone.js")
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', html)[1]
    assert "default-src 'none'" in policy and "script-src 'self'" in policy and f"connect-src {ph.RELAY};" in policy
    assert f'RELAY = "{ph.RELAY}"' in js and f"PIECE = {ph.PIECE}, MAX_PIECES = {ph.MAX_PIECES};" in js
    assert "innerHTML" not in js and "Storage" not in js and "document.cookie" not in js
    assert not re.search(r"<script(?! src=\"phone\.js\")|style=|\son\w+=", html)
