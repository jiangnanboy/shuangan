"""Tests for the exception hierarchy."""

from shuangan.exceptions import (
    AgentError,
    AssetNotFoundError,
    ConnectorAuthError,
    ConnectorError,
    ConnectorTimeoutError,
    DomainValidationError,
    LLMError,
    shuanganError,
    WorkflowError,
)


class TestExceptionHierarchy:
    """Verify exception inheritance."""

    def test_connector_errors_inherit_from_shuangan(self) -> None:
        assert issubclass(ConnectorError, shuanganError)
        assert issubclass(ConnectorAuthError, ConnectorError)
        assert issubclass(ConnectorTimeoutError, ConnectorError)

    def test_domain_errors_inherit_from_shuangan(self) -> None:
        assert issubclass(DomainValidationError, shuanganError)
        assert issubclass(AssetNotFoundError, shuanganError)

    def test_agent_errors_inherit_from_shuangan(self) -> None:
        assert issubclass(AgentError, shuanganError)
        assert issubclass(LLMError, AgentError)
        assert issubclass(WorkflowError, AgentError)

    def test_catch_all_with_shuangan_error(self) -> None:
        with self._raises_shuangan(ConnectorAuthError("bad creds")):
            pass

    def _raises_shuangan(self, exc: shuanganError):  # type: ignore[no-untyped-def]
        """Helper: assert that the exception is caught as shuanganError."""
        import contextlib

        @contextlib.contextmanager
        def _ctx():  # type: ignore[no-untyped-def]
            try:
                raise exc
            except shuanganError:
                yield

        return _ctx()
