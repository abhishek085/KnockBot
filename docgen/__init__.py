"""Builds the three pages in docs/ from the code. Run: python -m docgen (or: make docs).

Only system-architecture.html is in the repo. Git ignores the other two."""
from . import code_map, how_it_works, system_architecture

PAGES = [how_it_works, system_architecture, code_map]
