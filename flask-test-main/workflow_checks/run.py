"""Run the unchanged sealed unit contracts against this checkout or an explicit source."""
import os
from pathlib import Path
import unittest

if __name__ == '__main__':
    checks = Path(__file__).resolve().parent
    os.environ.setdefault('WORKFLOW_SOURCE', str(checks.parent / 'flask-test'))
    suite = unittest.defaultTestLoader.discover(str(checks), pattern='test_*.py')
    outcome = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not outcome.wasSuccessful())
