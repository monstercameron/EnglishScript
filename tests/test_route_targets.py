import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.web_targets import _run_headless_route, _route_table, build_hybrid_site, build_static_site, build_web_app


ROUTE_SOURCE = (
    "EnglishScript 1.13.\n"
    "Use the page library.\n"
    'There is a heading called Page whose wording is "Start".\n'
    'There is a link called Order whose wording is "Order 42" and whose target is "#/orders/42".\n'
    'At "/":\n'
    '  Set Page\'s wording to "Home".\n'
    '  Title the page "Home".\n'
    'At "/orders/{order id (whole number)}":\n'
    '  Set Page\'s wording to "Order {order id}".\n'
    '  Title the page "Order {order id}".\n'
    'At any other path:\n'
    '  Set Page\'s wording to "Missing".\n'
    '  Title the page "Page not found".\n'
)


class RouteTargetTests(unittest.TestCase):
    def test_public_route_source_compiles_to_typed_routes(self):
        program = compile_source(ROUTE_SOURCE)
        table = _route_table(program)
        self.assertIsNotNone(table)
        self.assertEqual([route.pattern for route in table.routes], [
            "/",
            "/orders/{order id (whole number)}",
        ])
        route, values = table.match("#/orders/42")
        self.assertEqual(route.pattern, "/orders/{order id (whole number)}")
        self.assertEqual(values, {"order id": 42})
        self.assertIsNone(table.match("/orders/not-a-number"))

    def test_static_and_hybrid_builds_prerender_concrete_parameter_links(self):
        static = build_static_site(ROUTE_SOURCE)
        hybrid = build_hybrid_site(ROUTE_SOURCE)
        self.assertIn("/orders/42", static.routes)
        self.assertIn("orders/42/index.html", static.files)
        self.assertIn(b"Home", static.files["index.html"])
        self.assertIn(b"Order 42", static.files["orders/42/index.html"])
        self.assertIn(b'href="orders/42/"', static.files["index.html"])
        self.assertIn("orders/42/index.html", hybrid.files)
        self.assertIn(b"Order 42", hybrid.files["orders/42/index.html"])

    def test_fallback_handles_unknown_and_mistyped_paths(self):
        program = compile_source(ROUTE_SOURCE)
        for path in ("/profs", "/orders/not-a-number"):
            with self.subTest(path=path):
                world, _ = _run_headless_route(program, path)
                state = world.libraries["page"]
                binding = next(
                    item for item in state["bound"].values()
                    if item.thing.name.casefold() == "page"
                )
                self.assertEqual(binding.thing.fields["wording"], "Missing")

    def test_browser_app_emits_hash_route_dispatch_and_runs_route_event(self):
        artifact = build_web_app(ROUTE_SOURCE)
        script = artifact.files["app.js"].decode("utf-8")
        self.assertIn("hashchange", script)
        self.assertIn("await this.act(r, \"changed\"", script)
        self.assertIn('"kind": "whole number"', script)
        self.assertIn("_routeValues(r.routeSpec, path)", script)
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is not installed")
        with tempfile.TemporaryDirectory() as temporary:
            module = Path(temporary) / "app.mjs"
            module.write_text(script, encoding="utf-8")
            run = subprocess.run(
                [node, "--input-type=module", "-e", (
                    "import {pathToFileURL} from 'node:url';"
                    "const app=await import(pathToFileURL(process.argv[1]));"
                    "const world=app.boot();"
                    "await world.navigate('/orders/42', false);"
                    "const page=world.resolveTarget('page');"
                    "if (world.getField(page,'wording') !== 'Order 42' || world.title !== 'Order 42') process.exit(3);"
                    "await world.navigate('/orders/not-a-number', false);"
                    "if (world.getField(page,'wording') !== 'Missing' || world.title !== 'Page not found') process.exit(4);"
                ), str(module)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_internal_dead_links_are_reported_without_rejecting_valid_routes(self):
        source = ROUTE_SOURCE + (
            'There is a link called Broken whose wording is "Broken" and whose target is "#/profs".\n'
        )
        artifact = build_static_site(source)
        self.assertTrue(any('Internal link "/profs"' in warning for warning in artifact.warnings))

    def test_unlinked_parameter_routes_are_reported_as_not_prerendered(self):
        source = ROUTE_SOURCE.replace(
            'There is a link called Order whose wording is "Order 42" and whose target is "#/orders/42".\n',
            "",
        )
        artifact = build_static_site(source)
        self.assertNotIn("/orders/42", artifact.routes)
        self.assertTrue(any("no linked concrete path" in warning for warning in artifact.warnings))


if __name__ == "__main__":
    unittest.main()
