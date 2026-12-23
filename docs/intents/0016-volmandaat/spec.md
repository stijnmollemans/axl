# Spec: AXL becomes Volmandaat

From [intent.md](intent.md).

| What | Before | After |
| --- | --- | --- |
| Project, app, site, guides | AXL | Volmandaat |
| Python package and import | `axl-proto`, `axl` | `volmandaat`, `volmandaat` |
| Error class | `AXLError` | `VolmandaatError` |
| Command | `axl` | `volmandaat` |
| Settings | `AXL_BROWSER`, `AXL_GGWAVE_LIB` | `VOLMANDAAT_BROWSER`, `VOLMANDAAT_GGWAVE_LIB` |
| Installers | `AXL-Setup-x64.exe` and others | `Volmandaat-Setup-x64.exe` and others |

What stays: the format AXL/1 with every string in its handshake and signatures, `axl.plan`, `axl.revoke`,
`axl.v1`, `/.well-known/axl`, `application/axl+cbor`, `site/axl.schema.json`, the labels in the audit log, and
the names in the C core, because firmware is built against them.

The Windows installer keeps its AppId, so it replaces the old app and removes its programs and shortcuts. The
Debian package replaces `axl-app`. On a Mac the old AXL.app stays until the user deletes it.
