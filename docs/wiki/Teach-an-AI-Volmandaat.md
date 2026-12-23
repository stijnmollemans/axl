# Teach an AI Volmandaat

Paste the primer from [PRIMER.md](https://github.com/stijnmollemans/volmandaat/blob/main/PRIMER.md) into the
system prompt of a model (`volmandaat primer` prints it). It is about 1,300 tokens. For a small
model, `volmandaat primer --chat` prints the same text and fourteen example turns as chat messages. How well a model
learns it differs: [which models were measured](https://github.com/stijnmollemans/volmandaat/blob/main/docs/models.md). The model writes
JSON; the runtime converts it to binary, signs and encrypts it, so the model never handles keys.

Three more files help a model, or the code around it, to get a message right:

- [axl.schema.json](https://stijnmollemans.github.io/volmandaat/axl.schema.json): JSON Schema of one message, for structured output or a validator
- [errors.json](https://stijnmollemans.github.io/volmandaat/errors.json): every error code, what it means, what to do next and whether a retry is safe
- `volmandaat check '<message>'`: names what is wrong with a message and prints the repair, also for a tool call written in the format of another protocol

How to wire this into a loop: section 4 of the [quickstart](../quickstart.md).
