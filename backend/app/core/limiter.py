"""Shared rate limiter (slowapi).

In-memory storage: correct for single-process deployments; for multiple
replicas point slowapi at Redis via storage_uri (env) — documented in README.
"""
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
