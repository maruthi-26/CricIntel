"""Vercel Python serverless entrypoint for CricIntel FastAPI app."""

from backend.app import app

__all__ = ["app"]
