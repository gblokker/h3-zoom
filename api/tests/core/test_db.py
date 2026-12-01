"""Application-owned shutdown behavior, without a database engine."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from api import main


class TestDatabaseLifespan:
    async def test_shutdown_disposes_engine_on_normal_and_exceptional_exit(
        self, monkeypatch: pytest.MonkeyPatch, subtests: pytest.Subtests
    ) -> None:
        for fails in (False, True):
            with subtests.test(fails=fails):
                disposed = []

                async def dispose():
                    disposed.append(True)

                monkeypatch.setattr(main, "engine", SimpleNamespace(dispose=dispose))
                expected = (
                    pytest.raises(RuntimeError, match="application failed")
                    if fails
                    else nullcontext()
                )
                with expected:
                    async with main.app.router.lifespan_context(main.app):
                        assert disposed == []
                        if fails:
                            raise RuntimeError("application failed")
                assert disposed == [True]
