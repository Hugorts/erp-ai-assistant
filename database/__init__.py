"""The complete application-facing API of the read-only ERP adapter."""

from .postgres_client import DataUnavailable, check, query

__all__ = ["DataUnavailable", "check", "query"]
