"""Exception types shared by the pipeline, adapters and CLI."""

from __future__ import annotations


class PipelineError(Exception):
    """Base class for all pipeline errors."""


class UsageError(PipelineError):
    """Invalid command-line usage or configuration (exit code 2)."""


class AdapterError(PipelineError):
    """An adapter could not open or normalize an asset or DCC scene."""


class UnsupportedFormatError(AdapterError):
    """No loader is registered for the asset's file extension."""
