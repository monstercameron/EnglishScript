import unittest

from englishscript import compile_source
from englishscript.libraries import page


class GuardedRouteMountTests(unittest.TestCase):
    def source(self):
        return '''Use the page library.
Let administrator be no.
There is a panel called Home.
There is a panel called Admin.
There is a panel called Public.
To install a source (text) into a destination (panel):
  Mount the source into destination.
At "/":
  Show Home.
  Title the page "Home".
At "/admin", when administrator is yes:
  Show Admin.
  Let destination be Admin.
  Install "Say ""invoice into archive""." into destination.
  Title the page "Administration".
At "/public":
  Mount "Say ""public content""." into Public.
At any other path:
  Show Home.
  Title the page "Home".
'''

    def test_guard_denies_mount_and_route_changes_clear_revoked_mount(self):
        world = compile_source(self.source()).run(lambda *_: None, testing=True)
        state = page._state(world)
        admin = world.named["admin"]
        public = world.named["public"]

        page.navigate(world, "/admin")
        self.assertNotIn(admin.serial, state.get("mounts", {}))
        self.assertIn("hidden", admin.marks)

        world.globals.vars["administrator"] = True
        page.navigate(world, "/admin")
        self.assertIn(admin.serial, state.get("mounts", {}))
        self.assertNotIn("hidden", admin.marks)

        world.globals.vars["administrator"] = False
        page.sync(world)
        self.assertNotIn(admin.serial, state.get("mounts", {}))

        world.globals.vars["administrator"] = True
        page.navigate(world, "/")
        self.assertNotIn(admin.serial, state.get("mounts", {}))
        self.assertIn("hidden", admin.marks)

        page.navigate(world, "/admin")
        self.assertIn(admin.serial, state.get("mounts", {}))
        self.assertNotIn("hidden", admin.marks)

        page.navigate(world, "/public")
        self.assertIn(public.serial, state.get("mounts", {}))
        self.assertNotIn(public.serial, state.get("guarded_route_mounts", {}))
        page.navigate(world, "/")
        self.assertIn(public.serial, state.get("mounts", {}))


if __name__ == "__main__":
    unittest.main()
