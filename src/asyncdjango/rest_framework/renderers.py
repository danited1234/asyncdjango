"""DRF's JSON renderer on orjson.

    REST_FRAMEWORK = {
        "DEFAULT_RENDERER_CLASSES": ["asyncdjango.rest_framework.renderers.ORJSONRenderer"],
    }

The output matches ``rest_framework.renderers.JSONRenderer`` byte for byte,
with two exceptions: NaN and infinite floats become ``null``, where DRF raises
``ValueError`` (with its default ``STRICT_JSON``), and floats below about 0.0001
are spelled differently with the same value (``1e-7`` for ``1e-07``). Output
orjson cannot produce (indentation, ``UNICODE_JSON = False``) and data it
refuses (non-string keys, integers past 64 bits) go to DRF's renderer.
"""

from __future__ import annotations

from typing import Any

import orjson
from rest_framework.renderers import JSONRenderer

# Dates, times, and dataclasses take DRF's encoder: orjson's own formats differ.
_OPTIONS = orjson.OPT_PASSTHROUGH_DATETIME | orjson.OPT_PASSTHROUGH_DATACLASS


class ORJSONRenderer(JSONRenderer):
    def render(self, data: Any, accepted_media_type: str | None = None,
               renderer_context: dict[str, Any] | None = None) -> bytes:
        if data is None:
            return b""
        if (self.ensure_ascii or not self.compact or not self.strict
                or self.get_indent(accepted_media_type, renderer_context or {}) is not None):
            return super().render(data, accepted_media_type, renderer_context)
        try:
            ret = orjson.dumps(data, default=self.encoder_class().default, option=_OPTIONS)
        except TypeError:
            # Includes errors from the encoder, which DRF's path raises again as they are.
            return super().render(data, accepted_media_type, renderer_context)
        if b"\xe2\x80" in ret:  # the first two bytes of U+2028 and U+2029
            ret = ret.replace(b"\xe2\x80\xa8", b"\\u2028").replace(b"\xe2\x80\xa9", b"\\u2029")
        return ret
