import warnings


def pytest_configure(config):
    # Silence noisy AsyncMock coroutine warnings emitted at GC time
    warnings.filterwarnings(
        "ignore",
        message="coroutine .* never awaited",
        category=RuntimeWarning,
    )
