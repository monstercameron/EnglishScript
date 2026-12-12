import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLANG = Path(os.environ.get("CLANG", r"C:\Program Files\LLVM\bin\clang.exe"))


HARNESS = r'''
#include "es_values.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define REQUIRE(condition) do { if (!(condition)) { fprintf(stderr, "failed at %d\n", __LINE__); return 1; } } while (0)

int main(void) {
    REQUIRE(sizeof(es_text_t) == 24);
    REQUIRE(sizeof(es_value_t) == 24);

    es_text_t short_text;
    REQUIRE(es_text_init_utf8(&short_text, "12345678901234567890123", 23));
    REQUIRE(es_text_length(&short_text) == 23);
    REQUIRE(memcmp(es_text_bytes(&short_text), "12345678901234567890123", 23) == 0);
    es_text_release(&short_text);

    es_text_t unicode;
    REQUIRE(es_text_init_utf8(&unicode, "caf\xc3\xa9", 5));
    REQUIRE(es_text_length(&unicode) == 5);
    es_text_release(&unicode);

    es_text_t invalid;
    REQUIRE(!es_text_init_utf8(&invalid, "\xc0\xaf", 2));

    es_text_t interned_a;
    es_text_t interned_b;
    REQUIRE(es_text_init_interned_utf8(&interned_a, "repeat", 6));
    REQUIRE(es_text_init_interned_utf8(&interned_b, "repeat", 6));
    REQUIRE(es_text_bytes(&interned_a) == es_text_bytes(&interned_b));
    REQUIRE(es_text_equal(&interned_a, &interned_b));
    es_text_release(&interned_a);
    REQUIRE(strcmp(es_text_bytes(&interned_b), "repeat") == 0);
    es_text_release(&interned_b);

    const char long_bytes[] = "a long text that is stored outside the 24 byte value";
    es_text_t long_text;
    REQUIRE(es_text_init_utf8(&long_text, long_bytes, sizeof(long_bytes) - 1));
    es_value_t text_value;
    REQUIRE(es_value_init_text(&text_value, &long_text));
    es_text_release(&long_text);
    es_text_t copied_text;
    REQUIRE(es_value_as_text(&text_value, &copied_text));
    REQUIRE(es_text_length(&copied_text) == sizeof(long_bytes) - 1);
    REQUIRE(memcmp(es_text_bytes(&copied_text), long_bytes, sizeof(long_bytes) - 1) == 0);
    es_text_release(&copied_text);

    es_list_builder_t *inner_builder = es_list_builder_create();
    REQUIRE(inner_builder != NULL);
    REQUIRE(es_list_builder_append(inner_builder, &text_value));
    es_value_t inner;
    REQUIRE(es_list_builder_finish(inner_builder, &inner));
    es_list_builder_destroy(inner_builder);
    es_value_release(&text_value);

    es_list_builder_t *outer_builder = es_list_builder_create();
    REQUIRE(outer_builder != NULL);
    REQUIRE(es_list_builder_append(outer_builder, &inner));
    es_value_t outer;
    REQUIRE(es_list_builder_finish(outer_builder, &outer));
    es_list_builder_destroy(outer_builder);
    es_value_release(&inner);
    REQUIRE(es_list_length(&outer) == 1);
    es_value_t extracted_inner;
    REQUIRE(es_list_get(&outer, 0, &extracted_inner));
    REQUIRE(es_list_length(&extracted_inner) == 1);
    es_value_t extracted_text;
    REQUIRE(es_list_get(&extracted_inner, 0, &extracted_text));
    REQUIRE(es_value_equal(&extracted_text, &extracted_text));
    es_text_t nested_text;
    REQUIRE(es_value_as_text(&extracted_text, &nested_text));
    REQUIRE(memcmp(es_text_bytes(&nested_text), long_bytes, sizeof(long_bytes) - 1) == 0);
    es_text_release(&nested_text);
    es_value_release(&extracted_text);

    es_list_builder_t *equal_builder = es_list_builder_create();
    REQUIRE(equal_builder != NULL);
    es_text_t equal_source;
    REQUIRE(es_text_init_utf8(&equal_source, long_bytes, sizeof(long_bytes) - 1));
    es_value_t equal_text;
    REQUIRE(es_value_init_text(&equal_text, &equal_source));
    es_text_release(&equal_source);
    REQUIRE(es_list_builder_append(equal_builder, &equal_text));
    es_value_t equal_list;
    REQUIRE(es_list_builder_finish(equal_builder, &equal_list));
    es_list_builder_destroy(equal_builder);
    REQUIRE(es_value_equal(&extracted_inner, &equal_list));
    es_value_release(&equal_text);
    es_value_release(&equal_list);
    es_value_release(&extracted_inner);

    es_set_builder_t *set_builder = es_set_builder_create();
    REQUIRE(set_builder != NULL);
    es_value_t one;
    es_value_t same_one;
    es_value_init_i64(&one, 1);
    es_value_init_i64(&same_one, 1);
    REQUIRE(es_set_builder_add(set_builder, &one));
    REQUIRE(es_set_builder_add(set_builder, &same_one));
    es_value_t set;
    REQUIRE(es_set_builder_finish(set_builder, &set));
    es_set_builder_destroy(set_builder);
    REQUIRE(es_set_length(&set) == 1);
    REQUIRE(es_set_contains(&set, &one));
    es_value_release(&one);
    es_value_release(&same_one);

    es_map_builder_t *map_builder = es_map_builder_create();
    REQUIRE(map_builder != NULL);
    es_value_t key;
    es_value_t first;
    es_value_t second;
    es_value_init_i64(&key, 7);
    es_value_init_i64(&first, 10);
    es_value_init_i64(&second, 11);
    REQUIRE(es_map_builder_put(map_builder, &key, &first));
    REQUIRE(es_map_builder_put(map_builder, &key, &second));
    es_value_t map;
    REQUIRE(es_map_builder_finish(map_builder, &map));
    es_map_builder_destroy(map_builder);
    REQUIRE(es_map_length(&map) == 1);
    es_value_t mapped;
    REQUIRE(es_map_get(&map, &key, &mapped) == 1);
    int64_t mapped_number = 0;
    REQUIRE(es_value_as_i64(&mapped, &mapped_number));
    REQUIRE(mapped_number == 11);
    es_value_t missing;
    es_value_init_i64(&missing, 99);
    int missing_result = es_map_get(&map, &missing, &mapped);
    fprintf(stderr, "map missing result %d\n", missing_result);
    REQUIRE(missing_result == 0);

    es_value_t copied_map;
    REQUIRE(es_value_copy(&copied_map, &map));
    es_value_release(&map);
    REQUIRE(es_map_get(&copied_map, &key, &mapped) == 1);
    es_value_release(&mapped);

    es_scratch_t scratch;
    REQUIRE(es_scratch_init(&scratch, 32));
    uint64_t mark = es_scratch_mark(&scratch);
    unsigned char *first_allocation = (unsigned char *)es_scratch_alloc(&scratch, 16, 16);
    REQUIRE(first_allocation != NULL && ((uintptr_t)first_allocation & 15) == 0);
    memset(first_allocation, 0x5a, 16);
    REQUIRE(es_scratch_alloc(&scratch, 4096, 8) != NULL);
    REQUIRE(es_scratch_rewind(&scratch, mark));
    unsigned char *reused = (unsigned char *)es_scratch_alloc(&scratch, 16, 16);
    REQUIRE(reused == first_allocation && reused[0] == 0x5a);
    es_scratch_destroy(&scratch);

    es_value_release(&copied_map);
    es_value_release(&key);
    es_value_release(&first);
    es_value_release(&second);
    es_value_release(&missing);
    es_value_release(&mapped);
    es_value_release(&set);
    es_value_release(&outer);
    return 0;
}
'''


class NativeValuesTests(unittest.TestCase):
    def test_native_values_on_host_target(self):
        clang = str(CLANG) if CLANG.is_file() else shutil.which("clang")
        if clang is None:
            self.skipTest("clang is not installed")
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "values_harness.c"
            executable = folder / "values_harness.exe"
            source.write_text(HARNESS, encoding="utf-8")
            subprocess.run(
                [
                    clang,
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    f"-I{ROOT / 'runtime'}",
                    str(source),
                    str(ROOT / "runtime" / "es_values.c"),
                    "-o",
                    str(executable),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
