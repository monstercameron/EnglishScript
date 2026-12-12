import unittest

from englishscript.libraries._routes import RouteTable, overlaps, parse


class RouteTests(unittest.TestCase):
    def test_matching_and_normalization(self):
        routes = RouteTable()
        routes.add('/')
        routes.add('/orders/{order id (whole number)}')
        route, values = routes.match('#/orders/42')
        self.assertEqual(route.pattern, '/orders/{order id (whole number)}')
        self.assertEqual(values, {'order id': 42})
        self.assertIsNone(routes.match('/orders/abc'))
        self.assertEqual(routes.match('#/')[1], {})

    def test_text_and_multiple_parameters(self):
        route = parse('/orders/{name (text)}/{page (whole number)}')
        self.assertEqual(route.match('/orders/hello/-2'), {'name': 'hello', 'page': -2})
        self.assertIsNone(route.match('/orders//2'))

    def test_ambiguous_patterns(self):
        routes = RouteTable()
        routes.add('/orders/{number (whole number)}', 3)
        with self.assertRaisesRegex(ValueError, 'same path shape'):
            routes.add('/orders/{name (text)}', 7)
        with self.assertRaisesRegex(ValueError, 'same path shape'):
            routes.add('/orders/42', 8)
        self.assertFalse(overlaps(parse('/orders/new'), parse('/orders/{id (whole number)}')))

    def test_invalid_patterns(self):
        for pattern in ('orders', '/orders/{id (number)}', '/orders/{id}', '/orders//new',
                        '/{id (text)}/{ID (whole number)}'):
            with self.subTest(pattern=pattern), self.assertRaises(ValueError):
                parse(pattern)


if __name__ == '__main__':
    unittest.main()
