/* The telephone's side of python/volmandaat/phone.py: link this telephone, see what waits, approve it.

   Nothing is stored by this page. The key is the handle of a passkey, so the telephone gives it back only
   after a fingerprint, a face or its code. Everything on the message service (ntfy.sh) is sealed with that
   key. An approval is a signature of the passkey under the SHA-256 of the answer, and the answer names the
   SHA-256 of the card that is on the screen.

   Volmandaat was conceived by Stijn Mollemans. See NOTICE. */
"use strict";
const RELAY = "https://ntfy.sh", LABEL = "volmandaat phone 1 ", PIECE = 2900, MAX_PIECES = 20;

// ---- the same sums as in phone.py
const utf8 = s => new TextEncoder().encode(s), text = b => new TextDecoder("utf-8", {fatal: true}).decode(b);
const join = (...parts) => { const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0)); let at = 0; for (const p of parts) { out.set(p, at); at += p.length; } return out; };
const b64 = b => { let s = ""; for (const x of new Uint8Array(b)) s += String.fromCharCode(x); return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); };
const unb64 = s => { if (!/^[A-Za-z0-9_-]*$/.test(s)) throw new Error("not base64url"); return Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0)); };
const random = n => crypto.getRandomValues(new Uint8Array(n));
const sha256 = async b => new Uint8Array(await crypto.subtle.digest("SHA-256", b));
const hex = b => [...b].map(x => x.toString(16).padStart(2, "0")).join("");
async function derive(secret, what, salt) {
  const k = await crypto.subtle.importKey("raw", secret, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({name: "HKDF", hash: "SHA-256", salt: salt || new Uint8Array(0), info: utf8(LABEL + what)}, k, 256));
}
const aes = (raw, use) => crypto.subtle.importKey("raw", raw, "AES-GCM", false, [use]);
const topic = async (secret, what) => "vm-" + b64(await derive(secret, what)).slice(0, 32);

class Line {  // seals towards the computer ("up") and opens what comes from it ("down")
  static async of(key) {
    const l = new Line(); l.key = key; l.parts = new Map();
    l.up = await aes(await derive(key, "up"), "encrypt"); l.down = await aes(await derive(key, "down"), "decrypt");
    l.topics = {up: await topic(key, "topic up"), down: await topic(key, "topic down"), ring: await topic(key, "topic ring")};
    return l;
  }
  async seal(value) {
    const data = utf8(JSON.stringify(value)), n = Math.ceil(data.length / PIECE), id = b64(random(8)), out = [];
    if (n > MAX_PIECES) throw new Error("too long");
    for (let i = 0; i < n; i++) {
      const iv = random(12), about = utf8(`${LABEL}up ${id} ${i} ${n}`);
      out.push(`1.${id}.${i}.${n}.` + b64(join(iv, new Uint8Array(await crypto.subtle.encrypt({name: "AES-GCM", iv, additionalData: about}, this.up, data.slice(i * PIECE, (i + 1) * PIECE))))));
    }
    return out;
  }
  async open(message) {
    const m = /^1\.([\w-]{11})\.(\d{1,2})\.(\d{1,2})\.([\w-]{38,4000})$/.exec(message); if (!m) return null;
    const i = +m[2], n = +m[3], id = m[1] + "." + n; if (i >= n || n > MAX_PIECES) return null;
    let cut;
    try { const raw = unb64(m[4]); cut = new Uint8Array(await crypto.subtle.decrypt({name: "AES-GCM", iv: raw.slice(0, 12), additionalData: utf8(`${LABEL}down ${m[1]} ${i} ${n}`)}, this.down, raw.slice(12))); } catch (e) { return null; }
    const parts = this.parts.get(id) || new Map(); parts.set(i, cut); this.parts.set(id, parts);
    if (this.parts.size > 8) this.parts.delete(this.parts.keys().next().value);
    if (parts.size < n) return null;
    this.parts.delete(id);
    try { return JSON.parse(text(join(...Array.from({length: n}, (_, j) => parts.get(j))))); } catch (e) { return null; }
  }
  async code(spki, id) {
    const k = await crypto.subtle.importKey("raw", await derive(this.key, "code"), {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
    const mac = new Uint8Array(await crypto.subtle.sign("HMAC", k, join(new Uint8Array([spki.length >> 8, spki.length & 255]), spki, id)));
    return String(mac.slice(0, 8).reduce((n, x) => n * 256n + BigInt(x), 0n) % 1000000n).padStart(6, "0");
  }
}
async function exchange(point) {  // the computer's public key from the QR code -> the common key, and our half
  const EC = {name: "ECDH", namedCurve: "P-256"}, mine = await crypto.subtle.generateKey(EC, false, ["deriveBits"]);
  const me = new Uint8Array(await crypto.subtle.exportKey("raw", mine.publicKey)), theirs = await crypto.subtle.importKey("raw", point, EC, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({name: "ECDH", public: theirs}, mine.privateKey, 256));
  return {me, key: await derive(shared, "key", join(point, me)), topic: await topic(point, "link topic")};
}
async function linkMessage(half, spki, id, name) {
  const iv = random(12), k = await aes(await derive(half.key, "link"), "encrypt"), said = utf8(JSON.stringify({spki: b64(spki), id: b64(id), name}));
  return "1.link." + b64(join(half.me, iv, new Uint8Array(await crypto.subtle.encrypt({name: "AES-GCM", iv, additionalData: utf8(LABEL + "link")}, k, said))));
}
const challenge = answer => sha256(join(utf8(LABEL + "answer\n"), utf8(answer)));

// ---- words
const T = {
  en: {link: "Link this telephone", link_d: "This telephone can then approve proposals of your office. It asks for your fingerprint, your face or the code of the telephone each time.", link_go: "Link", code: "Type this code on your computer", code_d: "The window on your computer has a field for it, under the QR code.", linked: "This telephone is linked.",
    open: "Approve proposals", open_d: "Open with your fingerprint, your face or the code of this telephone. The page itself keeps nothing on your telephone.", open_go: "Open", never: "Not linked yet? Open Volmandaat on your computer, choose My office and then Link a telephone.",
    busy: "Looking...", none: "Nothing is waiting for you.", live: "Your computer is connected", off: "Your computer does not answer", off_d: "Volmandaat has to be open on your computer. You can still answer what you see here. Your answer waits for at most 12 hours until the window opens.",
    book_1: "Book 1 invoice", book_n: "Book {n} invoices", pay_1: "Pay 1 invoice", pay_n: "Pay {n} invoices", total: "Together {sum}", ledger: "invoice {nr}, account {account}", to: "invoice {nr}, to {iban}", due: "due {day}", credit: "credit note", day: "Pay on", yes: "Approve {n} of {all}", no: "Refuse everything",
    book_d: "What you do not tick is refused.", pay_d: "What you do not tick is refused. No money moves until you upload the file at your bank and sign it there.", sent: "Sent. Waiting for your computer.", late: "Your computer has not answered yet. Your answer waits for at most 12 hours.", again: "Answer again",
    done_book: "Approved. This file is ready on your computer: {file}", done_pay: "Approved. The payment file is ready on your computer: {file}. Upload it at your bank and sign it there.", refused: "Refused. Nothing was booked or paid.", left: "{n} proposals are too long for this page. Answer them on your computer.",
    gone: "This telephone is no longer linked.", gone_d: "It was removed on the computer. You can delete the passkey of Volmandaat in the settings of your telephone.", ring: "Get a message when something is waiting", ring_1: "Install the free app ntfy from the App Store or Google Play.", ring_2: "On Android, press this link. On an iPhone, press + in ntfy and fill in this name as the topic:", ring_link: "Open in ntfy", ring_d: "The message only says that something is waiting. No names and no amounts.",
    home: "Bookmark this page or put it on your home screen, then you find it again.", cannot: "This browser cannot make a passkey. Open the address in Safari or Chrome.", stopped: "Not done. Try again.", net: "The message service cannot be reached. Look at your internet connection.", bad_qr: "This QR code is not complete. Make a new one on your computer.", phone: "telephone"},
  nl: {link: "Deze telefoon koppelen", link_d: "Daarna kunt u met deze telefoon voorstellen van uw kantoor goedkeuren. U geeft telkens uw vingerafdruk, uw gezicht of de code van de telefoon.", link_go: "Koppelen", code: "Typ deze code op uw computer", code_d: "In het venster op uw computer staat er een vak voor, onder de QR-code.", linked: "Deze telefoon is gekoppeld.",
    open: "Voorstellen goedkeuren", open_d: "Open met uw vingerafdruk, uw gezicht of de code van deze telefoon. De pagina zelf bewaart niets op uw telefoon.", open_go: "Openen", never: "Nog niet gekoppeld? Open Volmandaat op uw computer, kies Mijn kantoor en dan Telefoon koppelen.",
    busy: "Even kijken...", none: "Er wacht niets op u.", live: "Uw computer is verbonden", off: "Uw computer antwoordt niet", off_d: "Volmandaat moet openstaan op uw computer. U kunt wel al antwoorden op wat u hier ziet. Uw antwoord wacht hooguit 12 uur tot het venster opengaat.",
    book_1: "1 factuur boeken", book_n: "{n} facturen boeken", pay_1: "1 factuur betalen", pay_n: "{n} facturen betalen", total: "Samen {sum}", ledger: "factuur {nr}, rekening {account}", to: "factuur {nr}, naar {iban}", due: "vervalt op {day}", credit: "creditnota", day: "Betalen op", yes: "{n} van {all} goedkeuren", no: "Alles weigeren",
    book_d: "Wat u niet aanvinkt, wordt geweigerd.", pay_d: "Wat u niet aanvinkt, wordt geweigerd. Er vertrekt pas geld als u het bestand bij uw bank oplaadt en daar ondertekent.", sent: "Verstuurd. Uw computer moet het nog bevestigen.", late: "Uw computer heeft nog niet geantwoord. Uw antwoord blijft hooguit 12 uur wachten.", again: "Opnieuw antwoorden",
    done_book: "Goedgekeurd. Dit bestand staat klaar op uw computer: {file}", done_pay: "Goedgekeurd. Het betaalbestand staat klaar op uw computer: {file}. Laad het op bij uw bank en onderteken het daar.", refused: "Geweigerd. Er is niets geboekt of betaald.", left: "{n} voorstellen zijn te lang voor deze pagina. Beantwoord ze op uw computer.",
    gone: "Deze telefoon is niet meer gekoppeld.", gone_d: "Hij is op de computer verwijderd. U kunt de toegangssleutel van Volmandaat wissen in de instellingen van uw telefoon.", ring: "Een melding krijgen als er iets wacht", ring_1: "Installeer de gratis app ntfy uit de App Store of Google Play.", ring_2: "Op Android drukt u op deze link. Op een iPhone drukt u in ntfy op + en vult u deze naam in als topic:", ring_link: "Openen in ntfy", ring_d: "De melding zegt alleen dat er iets wacht. Er staan geen namen of bedragen in.",
    home: "Zet deze pagina bij uw favorieten of op uw beginscherm, dan vindt u ze terug.", cannot: "Deze browser kan geen toegangssleutel maken. Open het adres in Safari of Chrome.", stopped: "Niet gelukt. Probeer het opnieuw.", net: "De berichtendienst is niet bereikbaar. Kijk uw internetverbinding na.", bad_qr: "Deze QR-code is niet volledig. Maak een nieuwe op uw computer.", phone: "telefoon"},
  fr: {link: "Lier ce téléphone", link_d: "Ce téléphone pourra ensuite approuver les propositions de votre bureau. Il demande chaque fois votre empreinte, votre visage ou le code du téléphone.", link_go: "Lier", code: "Tapez ce code sur votre ordinateur", code_d: "La fenêtre sur votre ordinateur a un champ pour cela, sous le code QR.", linked: "Ce téléphone est lié.",
    open: "Approuver des propositions", open_d: "Ouvrez avec votre empreinte, votre visage ou le code de ce téléphone. La page elle-même ne garde rien sur votre téléphone.", open_go: "Ouvrir", never: "Pas encore lié ? Ouvrez Volmandaat sur votre ordinateur, choisissez Mon bureau puis Lier un téléphone.",
    busy: "Un instant...", none: "Rien ne vous attend.", live: "Votre ordinateur est connecté", off: "Votre ordinateur ne répond pas", off_d: "Volmandaat doit être ouvert sur votre ordinateur. Vous pouvez déjà répondre à ce que vous voyez ici. Votre réponse attend 12 heures au plus que la fenêtre s'ouvre.",
    book_1: "Comptabiliser 1 facture", book_n: "Comptabiliser {n} factures", pay_1: "Payer 1 facture", pay_n: "Payer {n} factures", total: "Ensemble {sum}", ledger: "facture {nr}, compte {account}", to: "facture {nr}, vers {iban}", due: "échéance le {day}", credit: "note de crédit", day: "Payer le", yes: "Approuver {n} sur {all}", no: "Tout refuser",
    book_d: "Ce que vous ne cochez pas est refusé.", pay_d: "Ce que vous ne cochez pas est refusé. L'argent ne part que lorsque vous chargez le fichier à votre banque et le signez là.", sent: "Envoyé. Votre ordinateur doit encore confirmer.", late: "Votre ordinateur n'a pas encore répondu. Votre réponse attend 12 heures au plus.", again: "Répondre à nouveau",
    done_book: "Approuvé. Ce fichier est prêt sur votre ordinateur : {file}", done_pay: "Approuvé. Le fichier de paiement est prêt sur votre ordinateur : {file}. Chargez-le à votre banque et signez-le là.", refused: "Refusé. Rien n'a été comptabilisé ni payé.", left: "{n} propositions sont trop longues pour cette page. Répondez-y sur votre ordinateur.",
    gone: "Ce téléphone n'est plus lié.", gone_d: "Il a été retiré sur l'ordinateur. Vous pouvez effacer la clé d'accès de Volmandaat dans les réglages de votre téléphone.", ring: "Recevoir un message quand quelque chose attend", ring_1: "Installez l'application gratuite ntfy depuis l'App Store ou Google Play.", ring_2: "Sur Android, appuyez sur ce lien. Sur un iPhone, appuyez sur + dans ntfy et indiquez ce nom comme topic :", ring_link: "Ouvrir dans ntfy", ring_d: "Le message dit seulement que quelque chose attend. Il ne contient ni noms ni montants.",
    home: "Ajoutez cette page à vos favoris ou à votre écran d'accueil pour la retrouver.", cannot: "Ce navigateur ne peut pas créer de clé d'accès. Ouvrez l'adresse dans Safari ou Chrome.", stopped: "Pas réussi. Réessayez.", net: "Le service de messages est injoignable. Vérifiez votre connexion internet.", bad_qr: "Ce code QR est incomplet. Créez-en un nouveau sur votre ordinateur.", phone: "téléphone"}};

function start() {
  const $ = id => document.getElementById(id), box = $("main"), fill = (s, v) => s.replace(/\{(\w+)\}/g, (_, k) => v[k] ?? "");
  let lang = "en", t = T.en;
  function speak(l) { if (!T[l] || l === lang) return; lang = l; t = T[l]; document.documentElement.lang = l; }
  const el = (tag, cls, s) => { const e = document.createElement(tag); if (cls) e.className = cls; if (s !== undefined) e.textContent = s; return e; };
  const card = (...kids) => { const c = el("section", "card"); c.append(...kids); return c; };
  const say = (cls, s) => el("p", "say " + cls, s);
  const place = () => lang === "en" ? "en-GB" : lang + "-BE";
  const money = (n, cur) => typeof n !== "number" ? "" : /^[A-Z]{3}$/.test(cur || "") ? new Intl.NumberFormat(lang === "en" ? "en-IE" : place(), {style: "currency", currency: cur}).format(n) : String(n);
  const day = d => /^\d{4}-\d\d-\d\d$/.test(d || "") ? new Date(d + "T12:00:00").toLocaleDateString(place(), {day: "numeric", month: "short", year: "numeric"}) : "";
  const fails = e => e instanceof TypeError ? t.net : t.stopped;
  function press(s, cls, fn, note) {  // one press is one request; what goes wrong is said below the button
    const b = el("button", cls, s); b.type = "button";
    b.addEventListener("click", async () => { b.disabled = true; note.hidden = true; try { await fn(); } catch (e) { console.warn(e); note.textContent = fails(e); note.hidden = false; } finally { b.disabled = false; } }); return b;
  }
  const note = () => { const n = say("bad", ""); n.hidden = true; n.setAttribute("role", "alert"); return n; };

  let line = null, stream = null, state = null, credential = null, linking = false, heard = 0, hiAt = Infinity, fresh = false, silent = false, gone = false, begun = false;
  const cards = new Map(), answers = new Map(), off = new Map(), days = new Map(), seen = new Set(), asked = new Set();

  // ---- the message service
  async function post(where, message) {
    const r = await fetch(`${RELAY}/${where}?firebase=no`, {method: "POST", body: message, credentials: "omit", referrerPolicy: "no-referrer", redirect: "error", cache: "no-store"});
    if (!r.ok) throw new TypeError("service " + r.status);
    return (await r.json()).time;
  }
  async function tell(value) { let at = 0; for (const p of await line.seal(value)) at = await post(line.topics.up, p); return at; }
  async function hi() { hiAt = Infinity; hiAt = await tell({k: "hi", have: [...cards.keys()]}); setTimeout(() => { silent = heard < hiAt; draw(); }, 10000); }
  function listen() {
    if (stream) stream.close();
    stream = new EventSource(`${RELAY}/${line.topics.down}/sse?since=all`);
    let turn = Promise.resolve();
    stream.addEventListener("message", e => { turn = turn.then(() => take(e.data)).catch(x => console.warn(x)); });
  }
  async function take(data) {
    let m; try { m = JSON.parse(data); } catch (e) { return; }
    if (m.event !== "message" || seen.has(m.id)) return; seen.add(m.id);
    const v = await line.open(String(m.message)); if (!v) return;
    if (m.time >= heard) heard = m.time; if (m.time >= hiAt) silent = false;
    if (v.k === "gone") { gone = true; stream.close(); return draw(); }
    if (v.k === "done") { const a = answers.get(v.card); if (a && a.t === v.t) Object.assign(a, {done: true, file: v.file, bad: v.bad}); return draw(); }
    if (v.k !== "state" || state && v.t < state.t) return;
    for (const c of v.cards) cards.set(hex(await sha256(utf8(c))), c);
    fresh = fresh || linking; state = v; speak(v.lang); linking = false; draw();
    const miss = v.list.filter(d => !cards.has(d) && !asked.has(d));
    if (begun && (miss.length || v.left && v.cards.length)) { for (const d of miss) asked.add(d); await hi(); }
  }
  async function begin(key) {
    line = await Line.of(key); listen(); draw();
    if (!linking) { await new Promise(r => setTimeout(r, 1200)); begun = true; await hi(); } else { begun = true; hiAt = 0; }
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && line && !gone && !linking) { listen(); hi().catch(() => {}); } });

  // ---- linking
  async function linkScreen(point) {
    const half = await exchange(point), n = note();
    const go = press(t.link_go, "main", async () => {
      const when = new Date().toLocaleDateString(place());
      const c = await navigator.credentials.create({publicKey: {challenge: random(32), rp: {id: location.hostname, name: "Volmandaat"}, user: {id: half.key, name: "Volmandaat " + when, displayName: "Volmandaat " + when},
        pubKeyCredParams: [{type: "public-key", alg: -7}], authenticatorSelection: {authenticatorAttachment: "platform", residentKey: "required", userVerification: "required"}, attestation: "none", timeout: 120000}});
      const spki = new Uint8Array(c.response.getPublicKey()), id = new Uint8Array(c.rawId), kind = /iPhone|iPad|Android/.exec(navigator.userAgent);
      credential = id; linking = true;
      await post(half.topic, await linkMessage(half, spki, id, kind ? kind[0] : t.phone));
      history.replaceState(null, "", location.pathname);
      const code = await (await Line.of(half.key)).code(spki, id);
      box.replaceChildren(card(el("h1", "", t.code), el("p", "code", code.slice(0, 3) + "\u2009" + code.slice(3)), el("p", "small", t.code_d)));
      await begin(half.key);
    }, n);
    box.replaceChildren(card(el("h1", "", t.link), el("p", "", t.link_d), go, n));
  }

  // ---- opening: the passkey gives the key back
  function openScreen() {
    const n = note(), go = press(t.open_go, "main", async () => {
      const c = await navigator.credentials.get({publicKey: {challenge: random(32), rpId: location.hostname, userVerification: "required", timeout: 120000}});
      const key = new Uint8Array(c.response.userHandle || []); if (key.length !== 32) throw new Error("another passkey");
      credential = new Uint8Array(c.rawId); await begin(key);
    }, n);
    box.replaceChildren(card(el("h1", "", t.open), el("p", "", t.open_d), go, n), el("p", "small", t.never));
  }

  // ---- what waits
  async function answer(id, yes, when) {
    const about = JSON.stringify({v: 1, card: id, yes, day: when, t: Math.floor(Date.now() / 1000)});
    const c = await navigator.credentials.get({publicKey: {challenge: await challenge(about), rpId: location.hostname, userVerification: "required", timeout: 120000, allowCredentials: [{type: "public-key", id: credential}]}});
    const a = {t: JSON.parse(about).t, kind: JSON.parse(cards.get(id)).kind, title: title(JSON.parse(cards.get(id)))};
    answers.set(id, a); fresh = false;
    try { await tell({k: "answer", answer: about, auth: b64(c.response.authenticatorData), client: b64(c.response.clientDataJSON), signature: b64(c.response.signature)}); } catch (e) { answers.delete(id); throw e; }
    setTimeout(() => { if (!a.done) { a.late = true; draw(); } }, 12000); draw();
  }
  const title = p => p.name + ", " + fill(t[p.kind + (p.rows.length === 1 ? "_1" : "_n")], {n: p.rows.length}).replace(/^./, x => x.toLowerCase());
  function proposal(id) {
    const p = JSON.parse(cards.get(id)), pay = p.kind === "pay", no = off.get(id) || new Set(); off.set(id, no);
    const c = card(), list = el("ul"), sum = el("p", "small"), n = note(), when = el("input"), on = () => p.rows.filter(r => !no.has(r.key));
    const yes = press("", "main", () => answer(id, on().map(r => r.key), pay ? when.value : null), n);
    const show = () => { yes.textContent = fill(t.yes, {n: on().length, all: p.rows.length}); yes.disabled = !on().length; if (pay) sum.textContent = fill(t.total, {sum: money(on().reduce((x, r) => x + Math.round(r.eur * 100), 0) / 100, "EUR")}); };
    for (const r of p.rows) {
      const li = el("li"), l = el("label"), b = el("input"); b.type = "checkbox"; b.checked = !no.has(r.key); b.addEventListener("change", () => { if (b.checked) no.delete(r.key); else no.add(r.key); show(); });
      const more = [fill(pay ? t.to : t.ledger, {nr: r.nr, account: r.account, iban: String(r.iban || "").replace(/(.{4})(?=.)/g, "$1 ")}), r.credit ? t.credit : "", day(r.due) && fill(t.due, {day: day(r.due)})].filter(Boolean).join(", ");
      l.append(b, el("b", "", r.name || ""), el("span", "n", pay ? money(r.eur, "EUR") : money(r.total, r.cur)), el("span", "d", more)); li.append(l); list.append(li);
    }
    c.classList.add("ask"); c.append(el("p", "small", p.name), el("h2", "", fill(t[p.kind + (p.rows.length === 1 ? "_1" : "_n")], {n: p.rows.length}))); if (pay) c.append(sum); c.append(list);
    if (pay) { const l = el("label", "day", t.day); when.type = "date"; when.required = true; when.min = state.today; when.value = days.get(id) || state.today; when.addEventListener("change", () => days.set(id, when.value)); l.append(when); c.append(l); }
    c.append(el("p", "small", pay ? t.pay_d : t.book_d), yes, press(t.no, "", () => answer(id, [], null), n), n); show(); return c;
  }
  function result(id, a) {
    const s = !a.done ? say("info", a.late ? t.late : t.sent) : a.bad ? say("bad", a.bad) : say("good", a.file ? fill(t["done_" + a.kind], a) : t.refused), c = card(el("p", "small", a.title), s);
    if (state.list.includes(id) && (a.bad || a.late && !a.done)) { const b = el("button", "", t.again); b.type = "button"; b.addEventListener("click", () => { answers.delete(id); draw(); }); c.append(b); }
    return c;
  }
  function ringHelp() {
    const d = el("details"), a = el("a", "", t.ring_link); a.href = `ntfy://${new URL(RELAY).host}/${line.topics.ring}?display=Volmandaat`; d.open = helpOpen; d.addEventListener("toggle", () => { helpOpen = d.open; });
    d.append(el("summary", "", t.ring), el("p", "", t.ring_1), el("p", "", t.ring_2), el("p", "mono", line.topics.ring), a, el("p", "small", t.ring_d), el("p", "small", t.home)); return card(d);
  }
  let helpOpen = false;
  function draw() {
    if (linking && !gone) return;           // the code stays on the screen until the computer answers
    if (gone) { $("live").textContent = ""; box.replaceChildren(card(el("h1", "", t.gone), el("p", "", t.gone_d))); return; }
    if (document.activeElement && document.activeElement.type === "date") { setTimeout(draw, 1500); return; }
    const out = []; $("live").textContent = silent ? t.off : state && heard >= hiAt ? t.live : t.busy;
    if (fresh) out.push(say("good", t.linked));
    if (silent) out.push(say("info", t.off_d));
    if (state) {
      const wait = state.list.filter(d => cards.has(d) && !answers.has(d));
      for (const d of wait) out.push(proposal(d));
      for (const [d, a] of [...answers].reverse()) out.push(result(d, a));
      if (state.left && !state.cards.length) out.push(say("info", fill(t.left, {n: state.left})));
      if (!wait.length && !answers.size) out.push(card(el("h1", "", t.none)));
    } else if (!silent) out.push(card(el("p", "", t.busy)));
    out.push(ringHelp()); box.replaceChildren(...out);
  }

  // ---- the start
  const m = /^#(en|nl|fr)\.([\w-]{87})$/.exec(location.hash);
  speak(m ? m[1] : (navigator.languages || [navigator.language]).map(l => l.slice(0, 2)).find(l => T[l]) || "en");
  if (!window.PublicKeyCredential) { box.replaceChildren(card(el("p", "", t.cannot))); return; }
  if (m) linkScreen(unb64(m[2])).catch(() => box.replaceChildren(card(el("p", "", t.bad_qr))));
  else if (location.hash.length > 1) box.replaceChildren(card(el("p", "", t.bad_qr)));
  else openScreen();
  addEventListener("hashchange", () => location.reload());
}
if (typeof document !== "undefined") start();
