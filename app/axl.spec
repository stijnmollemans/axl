# PyInstaller recipe for the AXL app. Run it through app/build.py, which sets the environment.
#
# One folder with two programs that share their files: `axl-app` (the window, no console) and
# `axl` (the command for a terminal). A folder, not a single self-unpacking file: it starts
# faster and virus scanners trust it more.
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

here = SPECPATH
version = os.environ["AXL_VERSION"]
licenses = os.environ["AXL_LICENSES"]  # a folder that app/build.py filled

hidden = collect_submodules("axl")  # `axl bridge`, `axl demo` and the others are loaded by name
datas = collect_data_files("axl") + [(licenses, "licenses")]
# optional extras of the reference that the app does not ship, and tools that happen to be installed
excludes = ["tkinter", "mcp", "noiseprotocol", "pytest", "PIL", "numpy", "obd", "pymodbus", "serial", "pip", "setuptools"]
icon = {"win32": os.path.join(here, "axl.ico"), "darwin": os.environ.get("AXL_ICNS")}.get(sys.platform)


def program(script, name, console):
    a = Analysis([os.path.join(here, script)], pathex=[os.path.join(here, "..", "python")],
                 hiddenimports=hidden, datas=datas, excludes=excludes)
    exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name=name, console=console, icon=icon,
              upx=False)
    return a, exe


gui, gui_exe = program("axl_app.py", "axl-app", console=False)
cli, cli_exe = program("axl_cli.py", "axl", console=True)
folder = COLLECT(gui_exe, cli_exe, gui.binaries + cli.binaries, gui.datas + cli.datas, name="axl", upx=False)

if sys.platform == "darwin":
    BUNDLE(folder, name="AXL.app", icon=icon, bundle_identifier="io.github.stijnmollemans.axl", version=version,
           info_plist={"CFBundleDisplayName": "AXL", "NSHighResolutionCapable": True,
                       "LSUIElement": True,  # the window belongs to the browser that shows it, so no second icon
                       "NSHumanReadableCopyright": "Copyright 2026 Stijn Mollemans. Apache License 2.0."})
