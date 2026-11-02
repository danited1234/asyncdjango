"""ORJSONRenderer returns exactly what DRF's JSONRenderer returns."""

import dataclasses
import datetime
import decimal
import enum
import json
import unittest
import uuid

from django.test import SimpleTestCase, override_settings
from django.utils.functional import lazystr
from django.utils.safestring import mark_safe
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.utils.serializer_helpers import ReturnDict, ReturnList

from asyncdjango.rest_framework.renderers import ORJSONRenderer
from asyncdjango.rest_framework.views import APIView

UTC = datetime.UTC
OFFSET = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


class Color(enum.IntEnum):
    RED = 1


@dataclasses.dataclass
class Point:
    x: int


class Items:
    def __iter__(self):
        return iter([1, 2])


def nested(depth):
    value = []
    for _ in range(depth):
        value = [value]
    return value


CASES = {
    "scalars": [None, True, False, 0, -1, 2**63 - 1, 1.5, 0.1, 1.0, 1e22, 0.0001, "", "text"],
    "unicode": "héllo ✓ 日本語 😀 \"quote\" \\ / \n \t \x7f \x00",
    "line separators": "a b c",
    "no separator but same prefix": "a…b€c",
    "containers": {"a": [1, {"b": [], "c": {}}], "d": (1, 2)},
    "key order": {"z": 1, "a": 2, "m": 3},
    "unicode key and separator key": {"é ": 1},
    "serializer data": ReturnDict({"a": ReturnList([1], serializer=None)}, serializer=None),
    "datetimes": [
        datetime.datetime(2026, 1, 2, 3, 4, 5),
        datetime.datetime(2026, 1, 2, 3, 4, 5, 123456),
        datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        datetime.datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC),
        datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=OFFSET),
    ],
    "dates and times": [datetime.date(2026, 1, 2), datetime.time(3, 4, 5),
                        datetime.time(3, 4, 5, 123456)],
    "timedelta": datetime.timedelta(days=1, seconds=2),
    "decimals": [decimal.Decimal("1.50"), decimal.Decimal("0"), decimal.Decimal("1E+3")],
    "uuid": uuid.UUID("12345678-1234-5678-1234-567812345678"),
    "lazy and safe strings": [lazystr("lazy"), mark_safe("safe")],
    "bytes": b"raw",
    "set": {1},
    "iterable": Items(),
    "int enum": Color.RED,
    # orjson refuses these; DRF's path takes over.
    "non-string keys": {2: "a", None: "b", True: "c", 1.5: "d"},
    "big integers": [2**64, -(2**64)],
    "deep nesting": nested(300),
}


class ParityTests(SimpleTestCase):
    def test_same_bytes_as_drf(self):
        for name, data in CASES.items():
            with self.subTest(name):
                self.assertEqual(ORJSONRenderer().render(data), JSONRenderer().render(data))

    def test_same_errors_as_drf(self):
        for data, error in [(object(), TypeError), (Point(1), TypeError),
                            (datetime.time(1, tzinfo=UTC), ValueError),
                            ("\ud800", UnicodeEncodeError)]:
            with self.subTest(repr(data)):
                with self.assertRaises(error) as drf:
                    JSONRenderer().render(data)
                with self.assertRaises(error) as ours:
                    ORJSONRenderer().render(data)
                self.assertEqual(str(ours.exception), str(drf.exception))

    def test_indentation_and_settings_use_drfs_path(self):
        data = {"a": ["é", 1]}
        for media_type, context in [("application/json; indent=4", None),
                                    ("application/json; indent=0", None),
                                    ("application/json", {"indent": 2})]:
            with self.subTest(media_type=media_type, context=context):
                self.assertEqual(ORJSONRenderer().render(data, media_type, context),
                                 JSONRenderer().render(data, media_type, context))

        class Ascii(ORJSONRenderer):
            ensure_ascii = True

        class Spaced(ORJSONRenderer):
            compact = False

        self.assertEqual(Ascii().render(data), b'{"a":["\\u00e9",1]}')
        self.assertEqual(Spaced().render({"a": 1}), b'{"a": 1}')

    def test_small_floats_keep_their_value_but_not_their_spelling(self):
        self.assertEqual(ORJSONRenderer().render(1e-7), b"1e-7")
        self.assertEqual(JSONRenderer().render(1e-7), b"1e-07")
        for value in [1e-5, 1e-7, 2.5e-9, 5e-324]:
            self.assertEqual(json.loads(ORJSONRenderer().render(value)), value)

    def test_nan_and_infinity_are_the_documented_difference(self):
        for value in [float("nan"), float("inf"), float("-inf")]:
            with self.assertRaises(ValueError):
                JSONRenderer().render(value)
            self.assertEqual(ORJSONRenderer().render([value]), b"[null]")


class ViewTests(unittest.IsolatedAsyncioTestCase):
    @override_settings(ALLOWED_HOSTS=["testserver"])
    async def test_async_view_renders_with_it(self):
        class View(APIView):
            renderer_classes = [ORJSONRenderer]

            async def get(self, request):
                return Response({"salary": "1.50", "when": datetime.date(2026, 1, 2)})

        response = await View.as_view()(APIRequestFactory().get("/"))
        response.render()
        self.assertEqual(response.content, b'{"salary":"1.50","when":"2026-01-02"}')
        self.assertEqual(response["Content-Type"], "application/json")
