"""Old mypy collector calls a removed pytest traceback display hook on failure."""
def pytest_collection_modifyitems(items):
    for item in items:
        collector = item.parent
        if (type(collector).__name__ == 'DataFileCollector' and
            type(collector).__module__ == 'mypy.test.data' and
            not hasattr(collector, '_prunetraceback')):
            # Keep the whole traceback. Never change the exception or its result.
            collector._prunetraceback = lambda excinfo: None
