# Teach an AI AXL

Paste the primer from [PRIMER.md](https://github.com/stijnmollemans/axl/blob/main/PRIMER.md) into the
system prompt of any model. It is about 400 tokens. The model writes JSON; the runtime converts it to
binary, signs and encrypts it, so the model never handles keys.
