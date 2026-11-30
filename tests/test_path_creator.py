import unittest

import numpy as np

from urh.cythonext import path_creator


class TestPathCreator(unittest.TestCase):
    def test_array_to_qpath_starts_with_move_to(self):
        """A path must start with a MoveTo, otherwise Qt >= 6.12 deserializes it as empty."""
        x = np.arange(5, dtype=np.int64)
        path = path_creator.array_to_QPath(x, np.arange(5, dtype=np.float32))
        self.assertEqual(path.elementCount(), 5)
        self.assertTrue(path.elementAt(0).isMoveTo())
        self.assertTrue(path.elementAt(1).isLineTo())

    def test_create_path_not_empty(self):
        """create_path must yield drawable paths for every supported sample type."""
        for dtype in (np.int8, np.uint8, np.int16, np.uint16, np.float32):
            for n in (1000, 40000):
                samples = (np.sin(np.arange(n) / 50) * 100).astype(dtype)
                paths = path_creator.create_path(samples, 0, n)
                self.assertEqual(len(paths), 1)
                self.assertGreater(paths[0].elementCount(), 0, msg=f"{dtype.__name__} n={n}")
