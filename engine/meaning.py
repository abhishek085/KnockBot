"""Finds memories by meaning, so "Find a vet" brings up "Has a dog called Milo".

It uses a small table of word vectors (potion-base-8M, MIT license) that is part of the container.
Nothing leaves it, and no model server is needed. Without the table, memories are found by their words.
"""
import array
import json
import logging
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("knockbot.meaning")


class Meaning:
    def __init__(self, folder):
        self.words, self.table, self.size = {}, None, 0
        folder = Path(folder)
        try:
            self.words = {w: i for i, w in enumerate((folder / "vocab.txt").read_text(encoding="utf-8").split("\n")) if w}
            data = (folder / "model.safetensors").read_bytes()
            start = 8 + int.from_bytes(data[:8], "little")
            info = json.loads(data[8:start])["embeddings"]
            if info["dtype"] != "F32":
                raise ValueError("another kind of table")
            self.table = array.array("f", data[start + info["data_offsets"][0]:start + info["data_offsets"][1]])
            self.size = info["shape"][1]
            log.info("finds memories by meaning words=%s", len(self.words))
        except (OSError, ValueError, KeyError) as e:
            log.warning("finds memories by words only (%s)", type(e).__name__)
        self.vector = lru_cache(4096)(self._vector)

    def _pieces(self, text):
        """Words as the table knows them; a word it doesn't know is cut into parts it does."""
        plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
        for word in re.findall(r"[^\W_]+|[^\w\s]|_", plain):
            found, at = [], 0
            while at < len(word):
                end = next((e for e in range(len(word), at, -1) if ("##" if at else "") + word[at:e] in self.words), None)
                if not end:
                    found = []
                    break
                found.append(self.words[("##" if at else "") + word[at:end]])
                at = end
            yield from found

    def _vector(self, text):
        rows = [self.table[i * self.size:(i + 1) * self.size] for i in self._pieces(text[:2000])] if self.table else []
        total = [math.fsum(column) for column in zip(*rows)]
        length = math.sqrt(math.sumprod(total, total)) if total else 0
        return tuple(x / length for x in total) if length else ()

    def near(self, a, b):
        """How close two texts are in meaning: about 0 (not at all) to 1 (the same)."""
        a, b = self.vector(a), self.vector(b)
        return math.sumprod(a, b) if a and b else 0.0
