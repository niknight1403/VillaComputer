import unittest
if __package__:
    from .route_metrics import RouteMetrics, WINDOW
else:
    from route_metrics import RouteMetrics, WINDOW


class RouteMetricsTests(unittest.TestCase):
    def test_insufficient_data_preserves_order(self):
        m = RouteMetrics()
        for _ in range(3):
            m.record("a:free", False, False, 2.0, True)
        self.assertEqual(m.rank(["a:free","b:free"],False,False),["a:free","b:free"])

    def test_reliability_precedes_speed_and_classes_are_separate(self):
        m = RouteMetrics()
        for _ in range(3):
            m.record("a:free",False,False,2.0,True)
            m.record("b:free",False,False,0.1,True)
        self.assertEqual(m.rank(["a:free","b:free"],False,False),["b:free","a:free"])
        m.record("b:free",False,False,0.1,False)
        self.assertEqual(m.rank(["a:free","b:free"],False,False),["a:free","b:free"])
        self.assertEqual(m.rank(["a:free","b:free"],True,False),["a:free","b:free"])

    def test_bounded_window(self):
        m = RouteMetrics()
        for _ in range(WINDOW+5):
            m.record("a:free",False,False,0.123,True)
        self.assertEqual(m.snapshot()[0]["samples"],WINDOW)
        self.assertEqual(m.snapshot()[0]["median_success_ms"],123)
