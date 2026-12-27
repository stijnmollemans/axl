"""Approving on a telephone (phone.py): linking, and what a forged, changed or repeated answer does."""
import json
import os
import threading
import time

import pytest
from _office import Caller, door
from _phone import Service, SoftPhone, until
from cryptography.hazmat.primitives.asymmetric import ec
from test_own_office import IBAN, KEY, NR, OWN

from volmandaat import phone as ph
from volmandaat.invoice import example_ubl
from volmandaat.office import Office, OfficeError, add_office_tools


@pytest.fixture
def office(tmp_path):
    o = Office(str(tmp_path / "office"))
    o.add_client("Buurtwinkel Janssens bv", "0456.789.034", [OWN])
    o.client(1).suppliers.confirm(NR, IBAN, "Groothandel Peeters bv")
    o.client(1).store("peeters.xml", example_ubl())
    return o


@pytest.fixture
def service():
    s = Service()
    yield s
    s.close()


@pytest.fixture
def phone(office):
    p = ph.Phone(office, threading.RLock(), lambda: "nl")
    yield p
    p.close()


def linked(phone, soft=None):
    """A telephone that is linked, without a message service in between."""
    soft = soft or SoftPhone()
    phone.link()
    _, text = soft.link(phone.view()["url"])
    assert phone._linking.hear(text)
    phone.code(soft.code)
    return soft


def propose(office):
    return office.client(1).propose("book", [{"key": KEY, "account": "604000"}])["id"]


def spki(phone):
    return ph._unb64(phone.phone["spki"])


# ---- linking

def test_the_digits_on_the_telephone_link_it(phone, office):
    assert phone.view() == {"state": "off"}
    phone.link()
    v = phone.view()
    assert v["state"] == "linking" and len(v["qr"]) == 49 and set("".join(v["qr"])) == {"0", "1"}
    soft = SoftPhone("iPhone\n\u202e van Els")
    _, text = soft.link(v["url"])
    phone._linking.hear(text)
    assert phone.view()["seen"]
    phone.code(soft.code[:3] + " " + soft.code[3:])
    v = phone.view()
    assert v["state"] == "on" and v["name"] == "iPhone van Els"
    path = os.path.join(office.folder, "phone.json")
    assert os.name == "nt" or os.stat(path).st_mode & 0o77 == 0
    again = ph.Phone(office, threading.RLock(), lambda: "nl")        # the next start
    assert again.view()["state"] == "on"
    with pytest.raises(OfficeError):
        again.link()                                                 # one telephone at a time
    again.remove()
    assert again.view() == {"state": "off"} and not os.path.exists(path)


def test_a_photo_of_the_screen_gives_nothing(phone):
    """The QR code holds a public key: it does not open what the telephone says, nor compute the digits."""
    phone.link()
    url = phone.view()["url"]
    soft, thief = SoftPhone(), SoftPhone()
    _, text = soft.link(url)
    thief.link(url)
    assert phone._linking.hear(text)
    assert thief.line.key != soft.line.key and thief.line.open("down", soft.line.seal("down", {"k": "x"})[0]) is None
    private = phone._linking._private.private_numbers().private_value.to_bytes(32, "big")
    assert ph._b64(private) not in url and private.hex() not in url


def test_wrong_digits_stop_the_linking(phone):
    phone.link()
    soft = SoftPhone()
    phone._linking.hear(soft.link(phone.view()["url"])[1])
    wrong = f"{(int(soft.code) + 1) % 10 ** 6:06d}"
    for _ in range(ph.MAX_TRIES):
        with pytest.raises(OfficeError):
            phone.code(wrong)
    assert phone.view() == {"state": "off"}
    with pytest.raises(OfficeError):
        phone.code(soft.code)


def test_two_telephones_with_the_same_digits_are_refused(phone, monkeypatch):
    monkeypatch.setattr(ph.Line, "code", lambda *_: "123456")
    phone.link()
    for _ in range(2):
        phone._linking.hear(SoftPhone().link(phone.view()["url"])[1])
    with pytest.raises(OfficeError):
        phone.code("123456")


def test_a_qr_code_is_good_for_ten_minutes(office):
    now = [time.time()]
    phone = ph.Phone(office, threading.RLock(), lambda: "nl", clock=lambda: now[0])
    phone.link()
    soft = SoftPhone()
    phone._linking.hear(soft.link(phone.view()["url"])[1])
    now[0] += ph.LINK_TIME
    with pytest.raises(OfficeError):
        phone.code(soft.code)
    assert phone.view() == {"state": "off"}


def test_what_strangers_send_while_linking_is_dropped(phone):
    phone.link()
    link = phone._linking
    text = SoftPhone().link(phone.view()["url"])[1]
    for bad in ("", "1.link.", "1.link." + "A" * 300, text[:-8], text[:20] + ("A" if text[20] != "A" else "B") + text[21:], None, "x" * 9000):
        assert not link.hear(bad)
    for _ in range(ph.MAX_FOUND + 3):
        link.hear(SoftPhone().link(phone.view()["url"])[1])
    assert len(link.found) == ph.MAX_FOUND


# ---- the sealed line

def test_a_piece_opens_once_complete_and_in_its_own_direction():
    line, value = ph.Line(os.urandom(32)), {"k": "x", "text": "é" * 5000}
    pieces = line.seal("down", value)
    assert len(pieces) == 4 and all(len(p) <= 4096 for p in pieces)
    assert [line.open("down", p) for p in reversed(pieces)] == [None, None, None, value]
    assert line.open("up", pieces[0]) is None                       # not sent back to its maker
    other = line.seal("down", value)
    mixed = [other[0], pieces[1], other[2], pieces[3]]
    assert [line.open("down", p) for p in mixed] == [None] * 4      # no message out of two
    number, i, n = pieces[0].split(".")[1:4]
    assert line.open("down", pieces[0].replace(f".{i}.{n}.", ".1.4.")) is None
    assert line.open("down", pieces[0].replace(f".{i}.{n}.", ".0.1.")) is None
    with pytest.raises(ValueError):
        line.seal("down", {"text": "x" * ph.PIECE * ph.MAX_PIECES})


# ---- an answer

def test_an_approval_counts_as_one_in_the_window(phone, office):
    soft = linked(phone)
    propose(office)
    (mark, (card, _, _)), = phone.cards().items()
    shown = json.loads(card)
    assert shown["name"] == "Buurtwinkel Janssens bv" and shown["rows"][0]["nr"] == "F2026-0412" and shown["rows"][0]["account"] == "604000"
    done = phone.answer(soft.answer(mark, [KEY]), spki(phone))
    assert done["file"] == "bookings-0001.csv" and "bad" not in done
    p = office.client(1).proposals.get(1)
    assert p["state"] == "approved" and p["by"] == "phone"
    assert not phone.cards()
    office.client(1).propose("pay", [{"key": KEY}])
    (mark, (card, _, _)), = phone.cards().items()
    assert json.loads(card)["rows"][0]["iban"] == IBAN and json.loads(card)["rows"][0]["eur"] == 598.07
    assert "bad" in phone.answer(soft.answer(mark, [KEY], day="2020-01-01"), spki(phone))
    assert phone.answer(soft.answer(mark, []), spki(phone))["file"] is None       # nothing ticked is a refusal
    assert office.client(1).proposals.get(2)["state"] == "refused"


def test_a_forged_or_changed_answer_does_nothing(phone, office):
    soft = linked(phone)
    propose(office)
    mark, = phone.cards()
    now = int(time.time())
    good = soft.answer(mark, [KEY])
    flipped = dict(good, answer=good["answer"].replace("[\"", "[ \""))
    bad = [soft.answer(mark, [KEY], key=ec.generate_private_key(ec.SECP256R1())), flipped,
           soft.answer(mark, [KEY], signed="another answer"), soft.answer(mark, [KEY], flags=0x01), soft.answer(mark, [KEY], flags=0x04),
           soft.answer(mark, [KEY], origin="https://example.org"), soft.answer(mark, [KEY], origin=ph.ORIGIN + ".example.org"),
           soft.answer(mark, [KEY], site="example.org"), soft.answer(mark, [KEY], kind="webauthn.create"),
           soft.answer(mark, [KEY], t=now - ph.MAX_AGE - 60), soft.answer(mark, [KEY], t=now + 3600), soft.answer(mark, [KEY], t=True),
           soft.answer(mark, KEY), soft.answer(mark, [KEY], day="tomorrow"), soft.answer(mark, [KEY], v=2),
           {"k": "answer"}, dict(good, auth=""), dict(good, client="AAAA"), dict(good, signature="*"), dict(good, answer=None)]
    for said in bad:
        assert phone.answer(said, spki(phone)) is None, said
    for keys in ([KEY, KEY], [KEY, "inv-x"]):
        assert "bad" in phone.answer(soft.answer(mark, keys), spki(phone))
    assert "bad" in phone.answer(soft.answer("0" * 64, [KEY]), spki(phone))
    assert office.client(1).proposals.get(1)["state"] == "waiting"
    assert "file" in phone.answer(good, spki(phone))                # the true one still works
    assert "bad" in phone.answer(good, spki(phone))                 # and only once
    assert len(os.listdir(office.client(1).out)) == 1


def test_a_card_that_changed_after_it_was_shown_is_refused(phone, office):
    soft = linked(phone)
    propose(office)
    mark, = phone.cards()
    office.change_client(1, name="Iemand anders bv")
    assert mark not in phone.cards()
    assert "bad" in phone.answer(soft.answer(mark, [KEY]), spki(phone))
    assert office.client(1).proposals.get(1)["state"] == "waiting"


def test_the_assistant_has_no_tool_for_the_telephone(office):
    host, owner = door()
    add_office_tools(host, office)
    assert not any("phone" in n for n in host.tools)
    assert "by" not in Caller(host, owner).res("office.proposals", {"client": 1})


def test_a_card_too_long_for_the_telephone_stays_in_the_window(phone):
    small, big = '{"id":1}', '{"id":2,"x":"' + "x" * ph.MAX_TEXT + '"}'
    s = phone.state({"a": (small, 1, 1), "b": (big, 1, 2), "c": (small, 1, 3)}, have={"c"})
    assert s["list"] == ["a", "c"] and s["cards"] == [small] and s["left"] == 1
    full = phone.state({f"{i:064d}": ("é" * 100, 1, i) for i in range(900)})
    assert len(ph.Line(bytes(32)).seal("down", full)) <= ph.MAX_PIECES


# ---- the whole way, over a message service

@pytest.fixture
def line(office, service):
    """An office and a telephone, each on their own side of the service. VOLMANDAAT_NTFY: use a real ntfy at this address."""
    relay = ph.Relay(os.environ.get("VOLMANDAAT_NTFY") or service.url)
    phone = ph.Phone(office, threading.RLock(), lambda: "nl", relay=relay, pause=0.05)
    soft = SoftPhone()
    phone.link()
    topic, text = soft.link(phone.view()["url"])
    relay.send(topic, "a stranger")
    relay.send(topic, text)
    until(lambda: phone.view()["seen"])
    phone.code(soft.code)

    def listen():
        for text, _ in relay.read(soft.line.topics["down"], "all"):
            if text:
                soft.hear(text)
    threading.Thread(target=listen, daemon=True).start()

    def say(value):
        for piece in soft.line.seal("up", value):
            relay.send(soft.line.topics["up"], piece)
    soft.say = say
    yield phone, soft, relay
    phone.close()


def test_over_the_service(line, office):
    phone, soft, relay = line
    until(lambda: soft.last)
    assert soft.last["lang"] == "nl" and soft.list == []
    propose(office)
    until(lambda: soft.list and soft.list[0] in soft.cards)
    soft.cards.clear()
    soft.say({"k": "hi", "have": []})                               # a telephone that opens the page later
    until(lambda: soft.list and soft.list[0] in soft.cards)
    soft.say(soft.answer(soft.list[0], [KEY]))
    until(lambda: soft.done)
    assert soft.done[0]["file"] == "bookings-0001.csv"
    until(lambda: soft.list == [])
    assert office.client(1).proposals.get(1)["by"] == "phone" and phone.view()["heard"]
    phone.remove()
    until(lambda: soft.done[-1]["k"] == "gone")


def test_the_service_reads_nothing(service, office):
    phone = ph.Phone(office, threading.RLock(), lambda: "nl", relay=ph.Relay(service.url), pause=0.05)
    soft = SoftPhone()
    phone.link()
    phone._linking.hear(soft.link(phone.view()["url"])[1])
    phone.code(soft.code)
    until(lambda: service.requests)
    propose(office)
    until(lambda: any("Title" in h for _, h, _ in service.requests))
    phone.close()
    for path, headers, text in service.requests:
        if path[1:] == soft.line.topics["ring"]:
            assert text == ph.RING["nl"] and headers["Click"] == ph.PAGE
        else:
            assert ph._PIECE.fullmatch(text) and headers["Firebase"] == "no"
        for word in ("Janssens", "Peeters", "F2026", IBAN, OWN, "598", office.folder):
            assert word not in path + text + str(headers)


def test_an_answer_waits_while_the_window_is_closed(line, office):
    phone, soft, relay = line
    propose(office)
    until(lambda: soft.list and soft.list[0] in soft.cards)
    phone.close()
    time.sleep(0.1)
    soft.say(soft.answer(soft.list[0], [KEY]))
    time.sleep(0.1)
    assert office.client(1).proposals.get(1)["state"] == "waiting"
    again = ph.Phone(office, threading.RLock(), lambda: "nl", relay=relay, pause=0.05)
    until(lambda: office.client(1).proposals.get(1)["state"] == "approved")
    until(lambda: soft.done)
    again.close()
    time.sleep(0.1)
    third = ph.Phone(office, threading.RLock(), lambda: "nl", relay=relay, pause=0.05)    # the service gives it again
    time.sleep(0.5)
    third.close()
    assert len(soft.done) == 1 and "bad" not in soft.done[0]


def test_a_telephone_removed_in_one_window_is_gone_in_the_other(line, office):
    phone, soft, relay = line
    propose(office)
    until(lambda: soft.list and soft.list[0] in soft.cards)
    other = ph.Phone(office, threading.RLock(), lambda: "nl")       # a second window on the same folder
    run = phone._run
    other.remove()
    for piece in soft.line.seal("up", soft.answer(soft.list[0], [KEY])):
        run.hear(piece, int(time.time()))
    assert office.client(1).proposals.get(1)["state"] == "waiting"
    assert phone.view() == {"state": "off"} and not os.path.exists(os.path.join(office.folder, "phone.json"))


def test_a_service_that_refuses_is_said_in_the_window(service, office):
    phone = ph.Phone(office, threading.RLock(), lambda: "nl", relay=ph.Relay(service.url), pause=0.05)
    service.fail = 429
    linked(phone)
    until(lambda: phone.view()["problem"])
    phone.close()


def test_the_client_follows_no_redirect(service):
    import http.server

    class Away(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", service.url + "/elsewhere")
            self.end_headers()

        log_message = lambda *_: None  # noqa: E731
    server = http.server.HTTPServer(("127.0.0.1", 0), Away)
    threading.Thread(target=server.handle_request, daemon=True).start()
    with pytest.raises(OSError):
        ph.Relay(f"http://127.0.0.1:{server.server_address[1]}").send("t", "x")
    server.server_close()
    assert not service.requests
