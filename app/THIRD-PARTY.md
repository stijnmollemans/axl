# What is packed with the AXL app

The app and the command `axl` are AXL's Python reference (Apache License 2.0, see `LICENSE` and
`NOTICE` in this folder), packed with what it needs to run without an installed Python. Where a
licence text travels with the component, the build copies it into this folder.

| Component | What it is here | Licence | Text |
| --- | --- | --- | --- |
| Python | the interpreter and its standard library, tkinter included | PSF License Agreement | `python-LICENSE.txt`, or https://docs.python.org/3/license.html |
| Tcl/Tk | the window toolkit behind tkinter | Tcl/Tk licence (BSD style) | https://www.tcl-lang.org/software/tcltk/license.html |
| cryptography | the cryptographic primitives | Apache-2.0 or BSD-3-Clause | `cryptography-LICENSE*` |
| OpenSSL | inside cryptography | Apache-2.0 | https://www.openssl.org/source/license.html |
| cffi, pycparser | used by cryptography on some systems | MIT, BSD-3-Clause | `cffi-LICENSE`, `pycparser-LICENSE` |
| PyInstaller bootloader | starts the packed program | GPL-2.0-or-later with an exception that allows packing programs under any licence | `pyinstaller-COPYING.txt` |

Not packed: the optional extras of the reference (the sound binding, which needs the ggwave
library, and pyserial for a car adapter on a serial port).
