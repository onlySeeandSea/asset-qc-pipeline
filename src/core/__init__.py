"""Core pipeline: scene model, configuration, path handling, orchestration and CLI.

This package depends only on the Python standard library. It must never import
``bpy``, ``maya`` or ``hou`` (enforced by ``tests/unit/test_architecture.py``).
"""

__version__ = "0.1.0"
