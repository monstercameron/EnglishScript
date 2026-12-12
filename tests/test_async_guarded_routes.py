import asyncio
import unittest

from englishscript import compile_source
from englishscript.libraries import page


SOURCE = '''Use the page library.
Let administrator be yes.
There is a panel called Stage.
At "/orders/{order id (whole number)}", when administrator is yes:
  Ask the model "Load this order." and let status (text) be the reply.
  Let child app be these lines:
    "Use the page library."
    "There is a router called Child whose path is ""/orders/{the order id}"".".
  Mount child app into Stage.
At any other path:
  Show Stage.
'''


class AsyncGuardedRouteMountTests(unittest.IsolatedAsyncioTestCase):
    async def start(self, first_path, change=None):
        program = compile_source(SOURCE)
        self.world = None

        async def model(*args):
            await asyncio.sleep(0.15)
            return "ready"

        async def events():
            await asyncio.sleep(0.025)
            page.navigate(self.world, first_path)
            if change is not None:
                await asyncio.sleep(0.035)
                change(self.world)

        def on_world(world):
            self.world = world
            asyncio.create_task(events())

        await program.run_async(out=lambda *_: None, model=model, on_world=on_world)
        await asyncio.sleep(0.30)
        return self.world

    def mounted_child_path(self):
        world = self.world
        stage = world.named['stage']
        mounted = page._state(world).get('mounts', {}).get(stage.serial)
        return None if mounted is None else mounted.named['child'].fields['path']

    async def test_delayed_mount_uses_only_the_matching_changed_typed_url(self):
        def navigate_again(world):
            page.navigate(world, '/orders/2')

        await self.start('/orders/1', navigate_again)
        self.assertEqual(self.mounted_child_path(), '/orders/2')

    async def test_delayed_mount_is_denied_after_same_url_guard_revocation(self):
        def revoke(world):
            world.globals.vars['administrator'] = False
            page.sync(world)

        await self.start('/orders/3', revoke)
        self.assertIsNone(self.mounted_child_path())


if __name__ == '__main__':
    unittest.main()
