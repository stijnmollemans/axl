# PyInstaller recipe for the Volmandaat app. Run it through app/build.py, which sets the environment.
#
# One folder with two programs that share their files: `volmandaat-app` (the window, no console) and
# `volmandaat` (the command for a terminal). A folder, not a single self-unpacking file: it starts
# faster and virus scanners trust it more.
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

here = SPECPATH
version = os.environ["VOLMANDAAT_VERSION"]
licenses = os.environ["VOLMANDAAT_LICENSES"]  # a folder that app/build.py filled

hidden = collect_submodules("volmandaat")  # `volmandaat bridge`, `volmandaat demo` and the others are loaded by name
datas = collect_data_files("volmandaat") + [(licenses, "licenses")]
# optional extras of the reference that the app does not ship, and tools that happen to be installed
excludes = ["tkinter", "mcp", "noiseprotocol", "pytest", "PIL", "numpy", "obd", "pymodbus", "serial", "pip", "setuptools"]
icon = {"win32": os.path.join(here, "volmandaat.ico"), "darwin": os.environ.get("VOLMANDAAT_ICNS")}.get(sys.platform)


def program(script, name, console):
    a = Analysis([os.path.join(here, script)], pathex=[os.path.join(here, "..", "python")],
                 hiddenimports=hidden, datas=datas, excludes=excludes)
    exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name=name, console=console, icon=icon,
              upx=False)
    return a, exe


gui, gui_exe = program("volmandaat_app.py", "volmandaat-app", console=False)
cli, cli_exe = program("volmandaat_cli.py", "volmandaat", console=True)
folder = COLLECT(gui_exe, cli_exe, gui.binaries + cli.binaries, gui.datas + cli.datas, name="volmandaat", upx=False)

if sys.platform == "darwin":
    BUNDLE(folder, name="Volmandaat.app", icon=icon, bundle_identifier="io.github.stijnmollemans.volmandaat", version=version,
           info_plist={"CFBundleDisplayName": "Volmandaat", "NSHighResolutionCapable": True,
                       "LSUIElement": True,  # the window belongs to the browser that shows it, so no second icon
                       "NSHumanReadableCopyright": "Copyright 2026 Stijn Mollemans. Apache License 2.0."})
