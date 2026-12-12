import unittest

from englishscript._combinators import ConfirmedMemo
from englishscript.lexer import EnglishError


class BoundedConfirmedMappingTests(unittest.TestCase):
    def test_maps_confirmed_keys_in_order_preserving_origin_and_using_cached_results(self):
        memo = ConfirmedMemo("rules-3")
        memo.remember("first", "cached", confirmed=True)
        calls = []
        result = memo.map_confirmed(
            ("first", "second", "third"),
            ("user_confirmed",) * 3,
            limit=3,
            on_miss=lambda key, origin: calls.append((key, origin)) or f"inferred-{key}",
        )
        self.assertEqual(
            [(item.key, item.key_origin, item.value, item.value_origin) for item in result],
            [
                ("first", "user_confirmed", "cached", "confirmed_cache"),
                ("second", "user_confirmed", "inferred-second", "model_inferred"),
                ("third", "user_confirmed", "inferred-third", "model_inferred"),
            ],
        )
        self.assertEqual(calls, [("second", "user_confirmed"), ("third", "user_confirmed")])

    def test_rejected_key_origin_blocks_every_cache_miss_operation(self):
        memo = ConfirmedMemo("rules-3")
        memo.remember("first", "cached", confirmed=True)
        calls = []
        with self.assertRaises(EnglishError):
            memo.map_confirmed(
                ("first", "unconfirmed", "third"),
                ("user_confirmed", "model_inferred", "user_confirmed"),
                limit=3,
                on_miss=lambda key, origin: calls.append((key, origin)) or "inferred",
            )
        self.assertEqual(calls, [])

    def test_over_limit_blocks_every_cache_miss_operation(self):
        memo = ConfirmedMemo("rules-3")
        calls = []
        with self.assertRaises(EnglishError) as raised:
            memo.map_confirmed(
                ("first", "second", "third"),
                ("user_confirmed",) * 3,
                limit=2,
                on_miss=lambda key, origin: calls.append(key) or "inferred",
            )
        self.assertEqual(raised.exception.key, "scan_limit")
        self.assertEqual(calls, [])

    def test_misaligned_origins_are_rejected_without_operations(self):
        memo = ConfirmedMemo("rules-3")
        calls = []
        with self.assertRaises(ValueError):
            memo.map_confirmed(("first",), (), limit=1,
                               on_miss=lambda key, origin: calls.append(key) or "inferred")
        self.assertEqual(calls, [])

    def test_stop_after_the_first_excess_key(self):
        def keys():
            yield "first"
            yield "second"
            self.fail("read beyond the first excess key")

        with self.assertRaises(EnglishError):
            ConfirmedMemo("v1").map_confirmed(keys(), (), limit=1)


if __name__ == "__main__":
    unittest.main()
