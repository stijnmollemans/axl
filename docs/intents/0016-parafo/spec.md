# Spec: AXL becomes Parafo

From [intent.md](intent.md).

| What | Before | After |
| --- | --- | --- |
| Project, app, site, guides | AXL | Parafo |
| Python package and import | `axl-proto`, `axl` | `parafo`, `parafo` |
| Error class | `AXLError` | `ParafoError` |
| Command | `axl` | `parafo` |
| Settings | `AXL_BROWSER`, `AXL_GGWAVE_LIB` | `PARAFO_BROWSER`, `PARAFO_GGWAVE_LIB` |
| Installers | `AXL-Setup-x64.exe` and others | `Parafo-Setup-x64.exe` and others |

What stays: the format AXL/1 with every string in its handshake and signatures, `axl.plan`, `axl.revoke`,
`axl.v1`, `/.well-known/axl`, `application/axl+cbor`, `site/axl.schema.json`, the labels in the audit log, and
the names in the C core, because firmware is built against them.

The Windows installer keeps its AppId, so it replaces the old app and removes its programs and shortcuts. The
Debian package replaces `axl-app`. On a Mac the old AXL.app stays until the user deletes it.
