"""A device with budgets, approvals and a list of withdrawn rights, from the reference
(python/volmandaat/guard.py), in the order python/volmandaat/bridge.py ToolHost._call applies them.

The C guard (c/src/axl_guard.c) is checked against this model twice: gen_vectors.py records a
story that every build of the C tests replays, and test_differential.py compares random calls.
"""
from volmandaat import guard, message as m, token
from volmandaat.bridge import _has_untrusted, _unwrap_untrusted
from volmandaat.schema import axl_to_json

E_MSG, E_TOKEN, E_REVOKED, E_BUDGET, E_APPROVAL, E_FULL = -4, -10, -17, -18, -19, -20
_CODES = {"denied": E_TOKEN, "over_budget": E_BUDGET, "approval_required": E_APPROVAL, "unavailable": E_FULL}


class PyDevice:
    def __init__(self, root, device, sizes, shares, clock):
        """sizes: rows of the withdrawn, budget and approval tables. clock: function -> now."""
        self.root, self.device, self.clock = root, device, clock
        self.revoked = guard.Revocations(size=sizes[0], shares=shares, clock=clock)
        self.budgets = guard.Budgets(size=sizes[1], shares=shares, clock=clock)
        self.approvals = guard.UsedApprovals(size=sizes[2], shares=shares, clock=clock)

    def check(self, chain, holder, op, target, args, sent, run):
        """One message with a capability. args: the arguments in text form, as a host gets them
        from a decoded message. sent: what ext.apr holds. Returns (code, detail): 0 or an error
        code of the C core; detail is the withdrawn token, or the keys of the approvers (missing,
        or used)."""
        text, args = args, axl_to_json(args)  # the checks see the names as the message carries them
        if _has_untrusted(text):
            args = _unwrap_untrusted(args)
        try:
            token.verify_chain(chain, self.root, holder, op, target, args, now=self.clock(), verifier=self.device,
                               terms=True)
        except token.TokenError:
            return E_TOKEN, None
        gone = self.revoked.hit(chain)
        if gone is not None:
            return E_REVOKED, gone
        if op != "call":
            return 0, None
        terms = token.chain_terms(chain)
        wanted, offered, act, used = guard.approvals_wanted(terms, args), [], None, []
        if wanted:
            if not isinstance(sent, list) or len(sent) > guard.MAX_APPROVALS or \
                    not all(isinstance(a, bytes) for a in sent):
                return E_MSG, None
            offered, act = sent, guard.act_hash(target, text)
        try:
            self.budgets.check(terms, args)
            used = self.approvals.find(wanted, offered, act, holder, self.device) if wanted else []
            if run:
                self.approvals.use(used)
                self.budgets.check(terms, args, commit=True)
        except guard.GuardError as e:
            code = _CODES[e.code]
            if code == E_APPROVAL:  # per rule that still waits: who may still sign, and how many of them must
                self.wanted = [([m.b64d(k[4:]) for k in [a["k"], *a.get("or", [])]], a.get("n", 1)) for a in e.meta["apr"]]
            self.again = (e.meta or {}).get("again", 0) if code == E_BUDGET else 0
            return code, [m.b64d(a["k"][4:]) for a in e.meta["apr"]] if code == E_APPROVAL else None
        return 0, [signer for _, _, signer in used]

    def revoke(self, record, chain, root, owner, dry):
        """A withdrawal. Returns (code, what Revocations.add returned or None)."""
        try:
            return 0, self.revoked.add(record, chain, root, verifier=self.device, owner=owner, dry=dry)
        except guard.GuardError as e:
            return _CODES[e.code], None
