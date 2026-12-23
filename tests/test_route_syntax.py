import unittest

from englishscript import compile_source, lint
from englishscript._route_syntax import is_at_line
from englishscript.lexer import read_source
from englishscript.libraries import _routes, page


class RouteMatcherTests(unittest.TestCase):
    def test_typed_path_parameters_and_exact_segments(self):
        route = _routes.parse("/orders/{order id (whole number)}")
        self.assertEqual(route.match("/orders/24"), {"order id": 24})
        self.assertIsNone(route.match("/orders/twenty-four"))
        self.assertIsNone(route.match("/orders/24/extra"))

    def test_text_parameters_accept_one_nonempty_segment(self):
        route = _routes.parse("/orders/{order id (text)}")
        self.assertEqual(route.match("/orders/order-42"), {"order id": "order-42"})
        self.assertIsNone(route.match("/orders/"))

    def test_overlapping_route_shapes_are_refused(self):
        routes = _routes.RouteTable()
        routes.add("/orders/{order id (text)}", 1)
        with self.assertRaisesRegex(ValueError, "same path shape"):
            routes.add("/orders/{number (whole number)}", 2)

    def test_whole_number_route_can_coexist_with_non_numeric_literal(self):
        routes = _routes.RouteTable()
        routes.add("/orders/{order id (whole number)}", 1)
        routes.add("/orders/new", 2)
        self.assertIsNotNone(routes.match("/orders/new"))

    def test_route_recognition_does_not_capture_other_at_syntax(self):
        line = read_source("At the same time:\n  Say \"one\".\n")[0]
        self.assertFalse(is_at_line(line))


class DeclarativeRouteTests(unittest.TestCase):
    def source(self):
        return '''Use the page library.
There is a panel called Home.
There is a panel called Order.
There is a panel called Missing.
At "/":
  Show Home.
  Title the page "Home".
At "/orders/{order id (whole number)}":
  Show Order.
  Title the page "Order {order id}".
At any other path:
  Show Missing.
  Title the page "Missing".
'''

    def test_route_reactions_run_on_initial_path_and_navigation(self):
        program = compile_source(self.source())
        world = program.run(lambda *_: None, testing=True)
        self.assertEqual(world.globals.vars["\0page:title"], "Home")
        self.assertNotIn("hidden", world.named["home"].marks)
        self.assertIn("hidden", world.named["order"].marks)

        page.navigate(world, "/orders/42")
        self.assertEqual(world.globals.vars["\0page:title"], "Order 42")
        self.assertNotIn("hidden", world.named["order"].marks)
        self.assertIn("hidden", world.named["home"].marks)

        page.navigate(world, "/orders/not-a-number")
        self.assertEqual(world.globals.vars["\0page:title"], "Missing")
        self.assertNotIn("hidden", world.named["missing"].marks)

    def test_text_parameter_binds_inside_route_block(self):
        source = '''Use the page library.
There is a panel called Order.
At "/orders/{order id (text)}":
  Show Order.
  Title the page "Order {order id}".
'''
        world = compile_source(source).run(lambda *_: None, testing=True)
        page.navigate(world, "/orders/spring-42")
        self.assertEqual(world.globals.vars["\0page:title"], "Order spring-42")

    def test_a_route_can_send_the_visitor_on_to_another_route(self):
        source = '''Use the page library.
There is a panel called Home.
At "/":
  Now Home is not hidden.
At "/other":
  Now Home is hidden.
At any other path:
  Go to "/".
'''
        world = compile_source(source).run(lambda *_: None, testing=True)
        page.navigate(world, "/other")
        self.assertIn("hidden", world.named["home"].marks)
        page.navigate(world, "/nowhere")
        self.assertEqual(world.globals.vars["\0page:route"], "/")
        self.assertNotIn("hidden", world.named["home"].marks)

    def test_overlapping_route_shapes_are_compile_errors(self):
        source = '''Use the page library.
At "/orders/{order id (text)}":
  Title the page "Text".
At "/orders/{number (whole number)}":
  Title the page "Number".
'''
        with self.assertRaisesRegex(Exception, "same path shape"):
            compile_source(source)

    def test_literal_internal_links_to_undeclared_routes_are_linted(self):
        source = '''Use the page library.
There is a link called Faculty whose wording is "Faculty" and whose target is "#/profs".
At "/":
  Title the page "Home".
'''
        found = lint(source)
        self.assertTrue(any("no \"At\" route matches \"/profs\"" in p.message for p in found), found)

    def test_link_to_parameterized_route_is_live(self):
        source = '''Use the page library.
There is a link called Orders whose wording is "Orders" and whose target is "/orders/42".
At "/orders/{order id (whole number)}":
  Title the page "Order".
'''
        found = lint(source)
        self.assertFalse(any("no \"At\" route matches" in p.message for p in found), found)

    def test_route_guard_hides_old_views_before_deciding_to_show_protected_view(self):
        source = '''Use the page library.
Let administrator be no.
There is a panel called Home.
There is a panel called Admin.
At "/":
  Show Home.
  Title the page "Home".
At "/admin", when administrator is yes:
  Show Admin.
  Title the page "Administration".
At any other path:
  Show Home.
  Title the page "Home".
'''
        program = compile_source(source)
        self.assertEqual(program.compiler.web_route_blocks[1].guard_text, "administrator is yes")
        symbols = next(body for _, body, line in program.compiler.reactions_sym if getattr(line, "route_block", None)
                       and line.route_block.guard_text)
        self.assertTrue(any(type(symbol).__name__ == "SIf" for symbol in symbols))
        world = program.run(lambda *_: None, testing=True)
        page.navigate(world, "/admin")
        self.assertIn("hidden", world.named["admin"].marks)
        self.assertIn("hidden", world.named["home"].marks)
        world.globals.vars["administrator"] = True
        page.navigate(world, "/")
        page.navigate(world, "/admin")
        self.assertNotIn("hidden", world.named["admin"].marks)
        self.assertIn("hidden", world.named["home"].marks)

    def test_only_one_fallback_route_is_allowed(self):
        source = '''Use the page library.
At any other path:
  Title the page "Missing".
At any other path:
  Title the page "Still missing".
'''
        with self.assertRaisesRegex(Exception, "Only one.*path"):
            compile_source(source)


if __name__ == "__main__":
    unittest.main()
