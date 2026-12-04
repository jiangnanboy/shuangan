"""shuangan exception hierarchy.

All exceptions inherit from shuanganError, enabling callers to catch
any framework error with a single ``except shuanganError`` clause.

Message contract: a ``shuanganError`` message is shown outside the process.
The agent's tool results, MCP tool and resource errors and workflow step
errors carry it (scrubbed of user-home and UNC paths), while any other
exception is shown by its type only (see
:func:`shuangan.agent.tool_errors.public_error_text`). So a message names
what failed and, at most, the type of the library exception behind it,
never that exception's text, a URL, a host, a credential, a connection
string or a backend value. Chain the library exception with
``raise ... from exc``: its text then stays in the server log.
"""


class shuanganError(Exception):
    """Base exception for all shuangan errors."""


# --- Connector errors ---


class ConnectorError(shuanganError):
    """Error communicating with an external system via a connector."""


class ConnectorAuthError(ConnectorError):
    """Authentication or authorization failure in a connector."""


class ConnectorTimeoutError(ConnectorError):
    """A connector operation timed out."""


class ConnectorConfigError(ConnectorError):
    """A connector's configuration is invalid or incomplete."""


class ConnectorSchemaError(ConnectorError):
    """A schema mapping does not match the external data source."""


class ConnectorLockedError(ConnectorError):
    """The target resource is locked by another process."""


class ConnectorTransientError(ConnectorError):
    """A transient error (deadlock, timeout) that may succeed on retry."""


class ConnectorDriverError(ConnectorError):
    """A required database driver is not installed on the system."""


class ConnectorDependencyError(ConnectorError):
    """A required Python package (extra) is not installed."""


class ConnectorUnsupportedFilterError(ConnectorError):
    """The connector cannot apply a filter it was given, so it refuses the read.

    Raised before any request to the backend, in place of dropping the filter
    (which would pass the unfiltered result off as the filtered one) or
    answering ``[]`` (which would read as "nothing matches"). The message names
    the filter and why it cannot be applied, never the caller's value. Catch it
    apart from other connector errors when the refusal is an expected outcome
    rather than a failure, e.g. to retry by a filter the backend does support.
    """


class SandboxViolationError(ConnectorError):
    """A write operation was blocked because sandbox mode is active."""


# --- Domain errors ---


class DomainValidationError(shuanganError):
    """A domain entity failed validation."""


class AssetNotFoundError(shuanganError):
    """The requested asset was not found in the registry."""


# --- Agent errors ---


class AgentError(shuanganError):
    """Error in the agent runtime layer."""


class LLMError(AgentError):
    """Error calling or processing an LLM response."""


class WorkflowError(AgentError):
    """Error executing a workflow step."""
