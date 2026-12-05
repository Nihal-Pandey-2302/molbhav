def pytest_configure(config):
    config.addinivalue_line("markers", "integration: needs a local Chrome (headless); skipped when there is none")
