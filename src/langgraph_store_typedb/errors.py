"""Exceptions raised by the TypeDB store."""

from __future__ import annotations


class TypeDBStoreError(Exception):
    """Base class for errors raised by the TypeDB store."""


class ConflictError(TypeDBStoreError):
    """A commit conflict could not be resolved after retries."""
