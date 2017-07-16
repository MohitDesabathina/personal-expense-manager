from __future__ import annotations

import gc
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def finalize_tk_objects_on_the_main_thread(request: pytest.FixtureRequest) -> Iterator[None]:
    """Keep background-worker allocations from collecting Tk objects off the GUI thread."""
    uses_tk = hasattr(request.module, "tk")
    if uses_tk:
        gc.collect()
    yield
    if uses_tk:
        gc.collect()
