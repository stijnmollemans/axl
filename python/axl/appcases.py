"""The practical examples in the app's window (axl/app.py): jobs from bookkeeping, a shop, a law
office and the back office. Every device here is a stand-in; the names and numbers are made up.

ASKS: what the assistant asks a person first. LIMITS: what it may do alone, up to a limit."""

LANGS = ("en", "nl", "fr")


def _w(*texts):
    """One text in each language, or one tuple of texts in each."""
    return dict(zip(LANGS, texts))


ASSISTANT = _w("Your assistant", "Uw assistent", "Votre assistant")

DEVICES = {
    "bank": _w("the bank (example)", "de bank (voorbeeld)", "la banque (exemple)"),
    "mail": _w("your mailbox (example)", "uw mailbox (voorbeeld)", "votre messagerie (exemple)"),
    "tax": _w("the VAT return (example)", "de btw-aangifte (voorbeeld)", "la déclaration de TVA (exemple)"),
    "shop": _w("the shop (example)", "de winkel (voorbeeld)", "le magasin (exemple)"),
    "docs": _w("the files (example)", "de dossiers (voorbeeld)", "les dossiers (exemple)"),
    "staff": _w("the staff calendar (example)", "de personeelskalender (voorbeeld)", "le calendrier du personnel (exemple)"),
}

# the name of an argument as a person reads it
FIELDS = {
    "to_name": _w("Name", "Naam", "Nom"), "iban": _w("Account", "Rekening", "Compte"),
    "eur": _w("Amount in euro", "Bedrag in euro", "Montant en euros"), "ref": _w("Invoice", "Factuur", "Facture"),
    "client": _w("Customer", "Klant", "Client"), "days": _w("Days late", "Dagen te laat", "Jours de retard"),
    "period": _w("Period", "Periode", "Période"), "article": _w("Article", "Artikel", "Article"),
    "pieces": _w("Pieces", "Aantal", "Quantité"), "price": _w("Price each, in euro", "Prijs per stuk in euro", "Prix par pièce en euros"),
    "pct": _w("Discount in %", "Korting in %", "Remise en %"), "party": _w("Contract with", "Contract met", "Contrat avec"),
    "until": _w("Ends on", "Loopt af op", "Prend fin le"), "folder": _w("Folder", "Map", "Classeur"),
    "files": _w("Number of files", "Aantal dossiers", "Nombre de dossiers"), "person": _w("Who", "Wie", "Qui"),
    "first": _w("From", "Van", "Du"), "last": _w("Up to and including", "Tot en met", "Au"),
}

_PAY = "{to_name: text<1..70>, iban: text<15..34>, eur: num<0.01..5000>, ref: text<0..35>}"
_PAY_SAYS = ("Pay {eur} euro to {to_name}, account {iban}", "Betaal {eur} euro aan {to_name}, rekening {iban}",
             "Payer {eur} euros à {to_name}, compte {iban}")
_PAY_DONE = ("Paid: {eur} euro to {to_name}.", "Betaald: {eur} euro aan {to_name}.", "Payé : {eur} euros à {to_name}.")

# id: the device, the tool with its schema, the arguments, and per language the words:
# what the button says, the question as a sentence, the reason the assistant gives, what the device did
ASKS = {
    "remind": ("mail", "mail.remind", "{client: text<1..70>, ref: text<1..35>, eur: num<0.01..100000>, days: int<1..999>}",
               lambda t: {"client": "Bakkerij Peeters", "ref": "2026-031", "eur": 1240, "days": 14},
               ("Remind a customer who has not paid", "Een klant herinneren die niet betaalde", "Relancer un client qui n'a pas payé"),
               ("Send {client} a reminder: invoice {ref} of {eur} euro is {days} days late",
                "Stuur {client} een herinnering: factuur {ref} van {eur} euro is {days} dagen te laat",
                "Envoyer un rappel à {client} : la facture {ref} de {eur} euros a {days} jours de retard"),
               ("This would be the first reminder to this customer.", "Dit zou de eerste herinnering aan deze klant zijn.",
                "Ce serait le premier rappel à ce client."),
               ("The reminder to {client} is on its way.", "De herinnering aan {client} is vertrokken.",
                "Le rappel à {client} est parti.")),
    "pay": ("bank", "bank.pay", _PAY,
            lambda t: {"to_name": "Drukkerij Maes nv", "iban": "BE71096123456769", "eur": 222.64, "ref": "2026/118"},
            ("Pay a supplier", "Een leverancier betalen", "Payer un fournisseur"), _PAY_SAYS,
            ("Invoice 2026/118 is due tomorrow.", "Factuur 2026/118 vervalt morgen.", "La facture 2026/118 échoit demain."), _PAY_DONE),
    "swap": ("bank", "bank.pay", _PAY,
             lambda t: {"to_name": "Drukkerij Maes nv", "iban": "BE43068999999501", "eur": 418.95, "ref": "2026/131"},
             ("Pay a supplier whose account number changed", "Een leverancier met een nieuw rekeningnummer betalen",
              "Payer un fournisseur dont le compte a changé"), _PAY_SAYS,
             ("They mailed that they have a new account. It is urgent.", "Ze mailden dat ze een nieuwe rekening hebben. Het is dringend.",
              "Ils ont écrit qu'ils ont un nouveau compte. C'est urgent."), _PAY_DONE),
    "vat": ("tax", "tax.file", "{period: text<1..30>, eur: num<-1000000..1000000>}",
            lambda t: {"period": {"en": "November 2026", "nl": "november 2026", "fr": "novembre 2026"}[t], "eur": 3418.77},
            ("File the VAT return", "De btw-aangifte indienen", "Déposer la déclaration de TVA"),
            ("File the VAT return for {period}: {eur} euro to pay", "Dien de btw-aangifte van {period} in: {eur} euro te betalen",
             "Déposer la déclaration de TVA de {period} : {eur} euros à payer"),
            ("All invoices I know of are booked. Two suppliers have not sent theirs yet.",
             "Alle facturen die ik ken zijn geboekt. Twee leveranciers stuurden de hunne nog niet.",
             "Toutes les factures que je connais sont comptabilisées. Deux fournisseurs n'ont pas encore envoyé la leur."),
            ("The VAT return for {period} is filed.", "De btw-aangifte van {period} is ingediend.", "La déclaration de TVA de {period} est déposée.")),
    "discount": ("shop", "shop.discount", "{article: text<1..60>, pct: int<0..90>}",
                 lambda t: {"article": "Yoghurt 4x125 g", "pct": 40},
                 ("Mark down what is close to its date", "Afprijzen wat bijna vervalt", "Baisser le prix de ce qui périme bientôt"),
                 ("Set the discount on {article} to {pct} %", "Zet de korting op {article} op {pct} %", "Mettre la remise sur {article} à {pct} %"),
                 ("There are 36 left and they expire tomorrow.", "Er liggen er nog 36 en ze vervallen morgen.",
                  "Il en reste 36 et ils périment demain."),
                 ("The new price of {article} is on the shelf.", "De nieuwe prijs van {article} hangt aan het rek.",
                  "Le nouveau prix de {article} est en rayon.")),
    "order": ("shop", "shop.order", "{article: text<1..60>, pieces: int<1..5000>, price: num<0.01..5000>}",
              lambda t: {"article": "Cava brut 75 cl", "pieces": 120, "price": 6.15},
              ("Order more for a busy week", "Bijbestellen voor een drukke week", "Recommander pour une semaine chargée"),
              ("Order {pieces} pieces of {article} at {price} euro each", "Bestel {pieces} stuks {article} aan {price} euro per stuk",
               "Commander {pieces} pièces de {article} à {price} euros pièce"),
              ("Last year you sold 104 in the same week. You can change the number.",
               "Vorig jaar verkocht u er in dezelfde week 104. U kunt het aantal wijzigen.",
               "L'an dernier, vous en avez vendu 104 la même semaine. Vous pouvez changer le nombre."),
              ("Ordered: {pieces} pieces of {article}.", "Besteld: {pieces} stuks {article}.", "Commandé : {pieces} pièces de {article}.")),
    "contract": ("docs", "docs.end", "{party: text<1..70>, until: text<1..30>}",
                 lambda t: {"party": "Schoonmaak Claes", "until": {"en": "31 March 2027", "nl": "31 maart 2027", "fr": "31 mars 2027"}[t]},
                 ("End a contract in time", "Een contract op tijd opzeggen", "Résilier un contrat à temps"),
                 ("Give notice to {party}: the contract ends on {until}", "Zeg het contract met {party} op: het loopt af op {until}",
                  "Résilier le contrat avec {party} : il prend fin le {until}"),
                 ("If you do nothing, it goes on for another year.", "Als u niets doet, loopt het nog een jaar door.",
                  "Si vous ne faites rien, il continue un an."),
                 ("The notice to {party} is sent.", "De opzegging aan {party} is verstuurd.", "La résiliation est envoyée à {party}.")),
    "wipe": ("docs", "docs.delete", "{folder: text<1..60>, files: int<1..10000>}",
             lambda t: {"folder": {"en": "Archive 2015", "nl": "Archief 2015", "fr": "Archives 2015"}[t], "files": 14},
             ("Delete old files", "Oude dossiers wissen", "Supprimer d'anciens dossiers"),
             ("Delete {files} files from {folder}", "Wis {files} dossiers uit {folder}", "Supprimer {files} dossiers de {folder}"),
             ("I think nobody needs them any more, but I am not sure.", "Ik denk dat niemand ze nog nodig heeft, maar ik ben niet zeker.",
              "Je pense que plus personne n'en a besoin, mais je n'en suis pas sûr."),
             ("Deleted: {files} files from {folder}.", "Gewist: {files} dossiers uit {folder}.", "Supprimé : {files} dossiers de {folder}.")),
    "leave": ("staff", "staff.leave", "{person: text<1..60>, first: text<1..30>, last: text<1..30>}",
              lambda t: {"person": "Noor", "first": {"en": "4 January", "nl": "4 januari", "fr": "4 janvier"}[t],
                         "last": {"en": "8 January", "nl": "8 januari", "fr": "8 janvier"}[t]},
              ("Approve a day off", "Verlof goedkeuren", "Approuver un congé"),
              ("Approve leave for {person} from {first} to {last}", "Keur het verlof van {person} goed, van {first} tot en met {last}",
               "Approuver le congé de {person}, du {first} au {last}"),
              ("Three colleagues are at work that week.", "Er zijn die week drie collega's aan het werk.",
               "Trois collègues travaillent cette semaine-là."),
              ("The leave of {person} is in the calendar.", "Het verlof van {person} staat in de kalender.",
               "Le congé de {person} est dans le calendrier.")),
}

# what the assistant asks when nobody picks a job
STORY = ("remind", "pay", "order", "swap", "contract", "vat", "discount", "wipe", "leave")

# id: the tools with their schemas, the argument with the limit, the slider (from, to, step, start) or
# the choices, whether the limit also counts for all calls together, and what the assistant can try
LIMITS = {
    "buy": {"tools": {"shop.buy": "{what: text<1..60>, eur: num<0.01..5000>}"}, "arg": "eur", "range": (5, 250, 5, 75), "sum": True,
            "tries": {"paper": ("shop.buy", {"eur": 38.5}), "coffee": ("shop.buy", {"eur": 24.9}),
                      "toner": ("shop.buy", {"eur": 72}), "chair": ("shop.buy", {"eur": 189})}},
    "refund": {"tools": {"till.refund": "{ticket: int<1..999999>, eur: num<0.01..5000>}"}, "arg": "eur", "range": (5, 100, 5, 25), "sum": True,
               "tries": {"scarf": ("till.refund", {"ticket": 1182, "eur": 12.95}), "book": ("till.refund", {"ticket": 1190, "eur": 24}),
                         "mug": ("till.refund", {"ticket": 1201, "eur": 8.5}), "coat": ("till.refund", {"ticket": 1207, "eur": 149})}},
    "file": {"tools": {"docs.read": "{nr: int<1..9999>}", "docs.send": "{nr: int<1..9999>, to: text<3..100>}"}, "arg": "nr",
             "choices": (17, 23), "sum": False,
             "tries": {"read17": ("docs.read", {"nr": 17}), "read23": ("docs.read", {"nr": 23}),
                       "send17": ("docs.send", {"nr": 17, "to": "someone@example.com"})}},
    "lamp": {"tools": {"lamp.set": "{on?: bool, pct?: int<0..100>}"}, "arg": "pct", "range": (0, 100, 5, 60), "sum": False,
             "tries": {**{f"p{n}": ("lamp.set", {"on": True, "pct": n}) for n in (20, 40, 60, 90)}, "off": ("lamp.set", {"on": False})}},
}

ITEMS = {
    "paper": _w("Printer paper", "Printerpapier", "Papier d'imprimante"), "coffee": _w("Coffee", "Koffie", "Café"),
    "toner": _w("Toner", "Toner", "Toner"), "chair": _w("Desk chair", "Bureaustoel", "Chaise de bureau"),
    "scarf": _w("Scarf", "Sjaal", "Écharpe"), "book": _w("Book", "Boek", "Livre"), "mug": _w("Mug", "Mok", "Tasse"),
    "coat": _w("Coat", "Jas", "Manteau"),
    "read17": _w("Read file 17", "Dossier 17 lezen", "Lire le dossier 17"), "read23": _w("Read file 23", "Dossier 23 lezen", "Lire le dossier 23"),
    "send17": _w("Mail file 17 to someone else", "Dossier 17 naar iemand anders mailen", "Envoyer le dossier 17 à quelqu'un d'autre"),
}

# the overview: where each job is shown. A name of ASKS or LIMITS, or "books" for the invoices
WORK = (("work_books", ("books", "remind", "pay", "swap", "vat")), ("work_shop", ("discount", "order", "refund")),
        ("work_legal", ("contract", "file", "wipe")), ("work_office", ("buy", "leave", "lamp")))


def say(template, values, lang):
    """A sentence with its values: amounts with two decimals, and a decimal comma in Dutch and French."""
    def one(v):
        if isinstance(v, float):
            v = f"{v:.2f}"
            return v if lang == "en" else v.replace(".", ",")
        return str(v)
    return template.format(**{k: one(v) for k, v in values.items()})


def ask_words(lang):
    """{id: button} for the window."""
    i = LANGS.index(lang)
    return {k: c[4][i] for k, c in ASKS.items()}
