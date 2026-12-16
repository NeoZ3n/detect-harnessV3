"""Composition root. Only explicitly imported local bundles are trusted."""

from core import registry
from examples.handoff import BUNDLE


def load() -> registry.Workflow:
    return registry.load(BUNDLE)
