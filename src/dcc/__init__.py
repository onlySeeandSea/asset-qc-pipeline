"""DCC and file-format adapters (free tools only: glTF, OpenUSD, Blender).

Each adapter converts its source into ``core.scene.Scene``. DCC application modules
(``bpy``) and ``pxr`` are imported inside adapter functions only, so
this package imports cleanly on a machine without any DCC installed.
"""
