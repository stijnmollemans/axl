# Teach an AI Volmandaat

Put the text from [PRIMER.md](https://github.com/stijnmollemans/axl/blob/main/PRIMER.md) in the system
prompt of the model. The command `volmandaat primer` prints it too. It is about 1,300 tokens. For a small
model, use `volmandaat primer --chat`. You then get the same text with fourteen example turns, as chat messages.

Some models learn it much better than others, see
[which models we measured](https://github.com/stijnmollemans/axl/blob/main/docs/models.md). The model
only writes JSON. Your runtime turns that into binary, signs it and encrypts it, so the model never holds a key.

You can also use these to get messages right:

- [axl.schema.json](https://stijnmollemans.github.io/axl/axl.schema.json) is the JSON Schema of one message, for structured output or a validator.
- [errors.json](https://stijnmollemans.github.io/axl/errors.json) says for every error code what it means, what to do next and whether you can safely try again.
- `volmandaat check '<message>'` says what is wrong with a message and prints the repair. It also understands a tool call in the format of another protocol.

Section 4 of the [quickstart](../quickstart.md) shows how to build this into a loop.
