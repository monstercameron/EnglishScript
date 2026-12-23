import unittest

from englishscript import EnglishError, compile_source, lint, prove_source
from englishscript.libraries import page


class RouteGuaranteeTests(unittest.TestCase):
    def test_guarded_route_proves_admin_view_is_omitted_and_omits_at_runtime(self):
        source = '''Use the page library.
Let admin be no.
There is a panel called Home.
There is a panel called Admin View.
There is a button called Revoke whose label is "Revoke".
At "/":
  Show Home.
At "/admin", when admin is yes:
  Show Admin View.
At any other path:
  Show Home.
The Admin View panel is provably omitted unless admin is yes.
'''
        results = [r for r in prove_source(source)[0] if "provably" in r.line.text]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

        world = compile_source(source).run(lambda *_: None)
        state = page._state(world)
        admin_view = world.named["admin view"]
        self.assertIn("omitted", admin_view.marks)
        self.assertNotIn(admin_view.serial, state["bound"])

        page.navigate(world, "/admin")
        self.assertIn("omitted", admin_view.marks)
        self.assertNotIn(admin_view.serial, state["bound"])

        world.globals.vars["admin"] = True
        page.navigate(world, "/admin")
        self.assertNotIn("omitted", admin_view.marks)
        self.assertNotIn("hidden", admin_view.marks)
        self.assertIn(admin_view.serial, state["bound"])

    def test_revoking_guard_in_englishscript_omits_guarded_view_without_navigating(self):
        source = '''Use the page library.
Let admin be yes.
There is a panel called Home.
There is a panel called Admin View.
There is a button called Revoke whose label is "Revoke".
Whenever Revoke becomes pressed:
  Set admin to no.
At "/":
  Show Home.
At "/admin", when admin is yes:
  Show Admin View.
'''
        world = compile_source(source).run(lambda *_: None)
        admin_view = world.named["admin view"]
        page.navigate(world, "/admin")
        self.assertNotIn("omitted", admin_view.marks)
        self.assertNotIn("hidden", admin_view.marks)
        page.press(world, "Revoke")
        self.assertIn("omitted", admin_view.marks)

    def test_unguarded_or_wrongly_guarded_view_never_proves_omitted(self):
        shared_view = '''Use the page library.
Let admin be no.
There is a panel called Home.
There is a panel called Admin View.
At "/":
  Show Home.
At "/preview":
  Show Admin View.
At "/admin", when admin is yes:
  Show Admin View.
The Admin View panel is provably omitted unless admin is yes.
'''
        with self.assertRaises(EnglishError):
            compile_source(shared_view)

        wrong_guard = '''Use the page library.
Ask "Admin?" and let admin (yes or no) be the reply.
Ask "Auditor?" and let auditor (yes or no) be the reply.
There is a panel called Home.
There is a panel called Admin View.
At "/":
  Show Home.
At "/admin", when admin is yes:
  Show Admin View.
The Admin View panel is provably omitted unless auditor is yes.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(wrong_guard)
        self.assertEqual(caught.exception.message, "Admin View can remain present unless auditor is yes.")

    def test_multiple_guarded_routes_for_same_view_combine_guards_with_or(self):
        source = '''Use the page library.
Ask "Admin?" and let admin (yes or no) be the reply.
Ask "Auditor?" and let auditor (yes or no) be the reply.
There is a panel called Home.
There is a panel called Audit View.
At "/":
  Show Home.
At "/admin/audit", when admin is yes:
  Show Audit View.
At "/auditor/audit", when auditor is yes:
  Show Audit View.
The Audit View panel is provably omitted unless admin is yes or auditor is yes.
'''
        results = [r for r in prove_source(source)[0] if "provably" in r.line.text]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "holds")

    def test_initial_root_route_marks_home_link_active(self):
        source = '''Use the page library.
There is a panel called Home.
There is a panel called Details.
There is a link called Home Link whose wording is "Home" and whose target is "#/".
There is a link called Details Link whose wording is "Details" and whose target is "#/details".
At "/":
  Show Home.
At "/details":
  Show Details.
'''
        world = compile_source(source).run(lambda *_: None)
        self.assertEqual(page.element(world, "Home Link").node.attributes.get("aria-current"), "page")
        self.assertNotIn("aria-current", page.element(world, "Details Link").node.attributes)
        page.navigate(world, "/details")
        self.assertNotIn("aria-current", page.element(world, "Home Link").node.attributes)
        self.assertEqual(page.element(world, "Details Link").node.attributes.get("aria-current"), "page")

    def test_dead_links_cover_set_target_go_to_reactions_procs_subkinds_and_missing_root(self):
        source = '''Use the page library.
A nav link is a kind of link.
There is a link called Home Link whose wording is "Home" and whose target is "/".
There is a nav link called Good Link whose wording is "Order 1" and whose target is "#/orders/1".
There is a nav link called Bad Subkind whose wording is "Typo" and whose target is "#/typo".
There is a link called Mutable whose wording is "Order 2" and whose target is "/orders/2".
Set Mutable's target to "#/profs".
There is a link called External whose wording is "Docs" and whose target is "https://example.com/docs".
There is a button called GoBtn whose label is "Go".
To jump away:
  Go to "#/nowhere".
Whenever GoBtn becomes pressed:
  Go to "#/dead".
At "/orders/{order id (whole number)}":
  Title the page "Order {order id}".
'''
        messages = [problem.message for problem in lint(source)]
        self.assertTrue(any('Link "Home Link" points to "/"' in m for m in messages), messages)
        self.assertTrue(any('Link "Bad Subkind" points to "#/typo"' in m for m in messages), messages)
        self.assertTrue(any('Link "Mutable" points to "#/profs"' in m for m in messages), messages)
        self.assertTrue(any('points to "#/nowhere"' in m for m in messages), messages)
        self.assertTrue(any('points to "#/dead"' in m for m in messages), messages)
        self.assertFalse(any("/orders/1" in m or "/orders/2" in m or "example.com" in m for m in messages), messages)

    def test_param_guarded_route_omits_view_when_param_guard_fails(self):
        source = '''Use the page library.
There is a panel called Order View.
There is a panel called Missing.
At "/orders/{order id (whole number)}", when order id is more than 0:
  Show Order View.
  Title the page "Order {order id}".
At any other path:
  Show Missing.
  Title the page "Missing".
'''
        world = compile_source(source).run(lambda *_: None)
        page.navigate(world, "/orders/5")
        self.assertNotIn("omitted", world.named["order view"].marks)
        self.assertNotIn("hidden", world.named["order view"].marks)
        page.navigate(world, "/orders/0")
        self.assertIn("omitted", world.named["order view"].marks)
        self.assertIn("hidden", world.named["order view"].marks)


if __name__ == "__main__":
    unittest.main()
