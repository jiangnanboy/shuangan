"""Workflow execution engine.

The :class:`WorkflowEngine` takes a :class:`~shuangan.workflows.models.Workflow`
definition and a trigger event, then executes each step sequentially —
resolving template variables, dispatching actions to connectors or
domain services, and handling errors according to per-step policies.
"""

from __future__ import annotations

import asyncio
import inspect
import re
import time
from typing import Any

import structlog

from shuangan.connectors.base import ConnectorRegistry
from shuangan.connectors.capabilities import Capability
from shuangan.exceptions import WorkflowError
from shuangan.observability.logging import traceback_text
from shuangan.observability.tracing import ActionTracer
from shuangan.workflows.models import (
    ErrorPolicy,
    Step,
    StepResult,
    Workflow,
    WorkflowContext,
    WorkflowResult,
)

logger = structlog.get_logger(__name__)

# Write verbs matched as plain substrings: deliberately over-gating, so a
# run-together or mid-name write ("sendmail", "bulk_update_wos") is still
# caught. See WorkflowEngine._is_write_action for the bias rationale.
_WRITE_SUBSTRINGS: tuple[str, ...] = (
    "approve",
    "assign",
    "cancel",
    "close",
    "complete",
    "create",
    "delete",
    "notify",
    "publish",
    "reject",
    "send",
    "submit",
    "update",
    "upsert",
    "write",
)
# "set" sits inside common read nouns ("assets", "dataset", "offset"), which
# made every asset read look like a write. Those nouns are removed before the
# "set" substring check, so "set" keeps over-gating everywhere else: "reset",
# "plc.preset", "bulkset", all-caps names like "OVERRIDESETPOINT".
_NOUNS_CONTAINING_SET = re.compile(r"asset|dataset|offset")


def _sandbox_placeholder(action: str, resolved_inputs: dict[str, Any]) -> dict[str, Any]:
    """Build the placeholder payload returned by intercepted write steps.

    The shape — ``{"__sandbox__": True, "action": ..., "inputs": ...}``
    — is the *only* signal downstream steps and guards have that an
    upstream write was simulated rather than executed.  Downstream
    code should treat ``__sandbox__`` as a stable marker key:

    >>> if isinstance(value, dict) and value.get("__sandbox__"):
    ...     # this step's output is a placeholder, not a real result
    ...     ...

    The legacy ``sandbox`` key is preserved as an alias for backwards
    compatibility with workflows that already inspect it; the
    ``__sandbox__`` form is preferred because the dunder prefix
    visibly distinguishes the marker from real domain keys (some
    real CMMS responses include a literal ``sandbox`` field).
    """
    return {
        "__sandbox__": True,
        "sandbox": True,  # legacy alias
        "action": action,
        "inputs": resolved_inputs,
    }


def _step_error_text(exc: Exception) -> str:
    """Return the ``StepResult.error`` text for a step or guard that raised.

    :func:`~shuangan.agent.tool_errors.public_error_text`: a ShuangAn error as
    ``<Type>: <message>``, its message scrubbed of user-home and UNC paths;
    any other exception as ``Unexpected error (<Type>). ...``, which names
    the type already. A workflow result reaches the model through the
    agent's ``execute_workflow`` tool and any caller that shows it, so a
    library exception's message (a URL, a host, a token, a backend value)
    stays in the ``step_error`` / ``guard_exception`` log.
    """
    # Imported here: shuangan.agent imports this module (the agent runs workflows).
    from shuangan.agent.tool_errors import public_error_text
    from shuangan.exceptions import shuanganError

    if isinstance(exc, shuanganError):
        return f"{type(exc).__name__}: {public_error_text(exc)}"
    return public_error_text(exc)


class WorkflowEngine:
    """Executes :class:`Workflow` definitions step by step.

    The engine resolves ``{step_name}`` and ``{trigger.*}`` template
    variables, dispatches each step's ``action`` to the appropriate
    handler, and records every step in the :class:`ActionTracer`.

    Args:
        registry: Connector registry for looking up connectors by
            capability.
        tracer: Action tracer for observability.
        llm: Optional LLM provider for ``agent.reason`` steps.
        services: Optional dict mapping service names to callables,
            e.g. ``{"failure_analyzer": analyzer_instance}``.
        sandbox: If ``True``, write actions are logged but not executed
            — read-only actions still run normally.

    Example:
        ```python
        from shuangan.workflows import WorkflowEngine, Workflow, Step

        engine = WorkflowEngine(registry=registry, tracer=tracer)
        result = await engine.execute(my_workflow, {"asset_id": "P-201"})
        ```
    """

    def __init__(
        self,
        *,
        registry: ConnectorRegistry | None = None,
        tracer: ActionTracer | None = None,
        llm: Any = None,
        services: dict[str, Any] | None = None,
        sandbox: bool = False,
    ) -> None:
        self._registry = registry or ConnectorRegistry()
        self._tracer = tracer or ActionTracer()
        self._llm = llm
        self._services = services or {}
        self.sandbox = sandbox

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def execute(
        self,
        workflow: Workflow,
        trigger_event: dict[str, Any] | None = None,
    ) -> WorkflowResult:
        """Execute a workflow from start to finish.

        Args:
            workflow: The workflow definition.
            trigger_event: The event data that triggered the workflow.

        Returns:
            A :class:`WorkflowResult` with per-step results.

        Raises:
            WorkflowError: If a step fails with :attr:`ErrorPolicy.STOP`.
        """
        trigger_event = trigger_event or {}
        self._validate_workflow(workflow)
        context = WorkflowContext(trigger_event)
        step_results: list[StepResult] = []
        overall_success = True
        start = time.perf_counter()

        logger.info(
            "workflow_start",
            workflow=workflow.name,
            trigger=trigger_event,
            step_count=len(workflow.steps),
            sandbox=self.sandbox,
        )

        for step in workflow.steps:
            result = await self._execute_step(step, context)
            step_results.append(result)

            if result.success and not result.skipped:
                context.set_step_output(step.name, result.output)
            elif result.error is not None:
                # Failed, or skipped after an error: later templates say so.
                context.mark_step_failed(step.name)

            if not result.success:
                overall_success = False
                if step.on_error == ErrorPolicy.STOP:
                    logger.error(
                        "workflow_stopped",
                        workflow=workflow.name,
                        failed_step=step.name,
                        error=result.error,
                    )
                    break

        elapsed = (time.perf_counter() - start) * 1000

        logger.info(
            "workflow_complete",
            workflow=workflow.name,
            success=overall_success,
            duration_ms=round(elapsed, 2),
            steps_executed=len(step_results),
        )

        return WorkflowResult(
            workflow_name=workflow.name,
            trigger_event=trigger_event,
            step_results=step_results,
            success=overall_success,
            duration_ms=round(elapsed, 2),
        )

    # ------------------------------------------------------------------
    # Step execution
    # ------------------------------------------------------------------

    async def _execute_step(
        self,
        step: Step,
        context: WorkflowContext,
    ) -> StepResult:
        """Execute a single step with guard check, error handling, and tracing."""
        # Guard condition check
        if step.guard is not None:
            guard_error: str | None = None
            try:
                should_run = step.guard.check(context.as_dict())
            except Exception as exc:
                logger.warning(
                    "guard_exception",
                    step=step.name,
                    guard=step.guard.description,
                    exception=traceback_text(exc),
                )
                should_run = False
                guard_error = f"Guard raised {_step_error_text(exc)}"
            if not should_run:
                logger.info(
                    "step_skipped_guard",
                    step=step.name,
                    guard=step.guard.description,
                )
                # guard_error stays None when the guard returned False: that
                # skip is deliberate, unlike one caused by a crashing guard.
                return StepResult(step_name=step.name, skipped=True, error=guard_error)

        attempts = 1 + (step.retries if step.on_error == ErrorPolicy.RETRY else 0)

        for attempt in range(1, attempts + 1):
            start = time.perf_counter()
            try:
                with self._tracer.trace(
                    "workflow_step",
                    operation=step.name,
                ) as span:
                    if step.timeout_seconds is not None:
                        output = await asyncio.wait_for(
                            self._dispatch_action(step, context),
                            timeout=step.timeout_seconds,
                        )
                    else:
                        output = await self._dispatch_action(step, context)
                    span.output_summary = str(output)[:200]

                elapsed = (time.perf_counter() - start) * 1000
                logger.info(
                    "step_complete",
                    step=step.name,
                    attempt=attempt,
                    duration_ms=round(elapsed, 2),
                )
                return StepResult(
                    step_name=step.name,
                    output=output,
                    success=True,
                    duration_ms=round(elapsed, 2),
                )

            except TimeoutError:
                elapsed = (time.perf_counter() - start) * 1000
                error_msg = f"Step '{step.name}' timed out after {step.timeout_seconds}s"
                logger.warning(
                    "step_timeout",
                    step=step.name,
                    attempt=attempt,
                    timeout=step.timeout_seconds,
                )
                # A timed-out WRITE may have already been applied before
                # ``wait_for`` cancelled it — retrying a non-idempotent write
                # would duplicate it. Never retry write steps on timeout,
                # regardless of remaining attempts; reads are safe to retry.
                if attempt < attempts and not self._is_write_action(step.action, step=step):
                    continue
                return self._handle_step_failure(step, error_msg, elapsed)

            except Exception as exc:
                from shuangan.agent.tool_errors import error_diagnostics

                elapsed = (time.perf_counter() - start) * 1000
                error_msg = _step_error_text(exc)
                # The step's error shows only the value-free text; the full
                # message, with the traceback of an exception that is not a
                # ShuangAn error (or the cause's type for one), stays here.
                logger.warning(
                    "step_error",
                    step=step.name,
                    attempt=attempt,
                    error=f"{type(exc).__name__}: {exc}",
                    **error_diagnostics(exc),
                )
                # Same idempotency hazard as the timeout branch: a write
                # that raises *after* the server already applied it would be
                # duplicated by a retry. This layer cannot tell "failed before
                # apply" from "failed after apply", so never retry a write step
                # on any error; reads retry.
                if attempt < attempts and not self._is_write_action(step.action, step=step):
                    continue
                return self._handle_step_failure(step, error_msg, elapsed)

        # Should not reach here, but be safe
        return StepResult(
            step_name=step.name, success=False, error="Unexpected"
        )  # pragma: no cover

    def _handle_step_failure(
        self,
        step: Step,
        error_msg: str,
        elapsed_ms: float,
    ) -> StepResult:
        """Apply the step's error policy after all retries are exhausted."""
        if step.on_error == ErrorPolicy.SKIP:
            logger.info("step_skipped_error", step=step.name, error=error_msg)
            # Keep the error: it is what tells this skip apart from a guard skip.
            return StepResult(
                step_name=step.name,
                success=True,
                skipped=True,
                error=error_msg,
                duration_ms=round(elapsed_ms, 2),
            )

        if step.on_error == ErrorPolicy.NOTIFY:
            logger.error("step_failed_notify", step=step.name, error=error_msg)
            return StepResult(
                step_name=step.name,
                success=False,
                error=error_msg,
                duration_ms=round(elapsed_ms, 2),
            )

        # ErrorPolicy.STOP or ErrorPolicy.RETRY (retries exhausted)
        return StepResult(
            step_name=step.name,
            success=False,
            error=error_msg,
            duration_ms=round(elapsed_ms, 2),
        )

    # ------------------------------------------------------------------
    # Action dispatch
    # ------------------------------------------------------------------

    async def _dispatch_action(
        self,
        step: Step,
        context: WorkflowContext,
    ) -> Any:
        """Route a step's action string to the appropriate handler.

        Action routing:

        * ``agent.reason`` — call the LLM with the step's resolved prompt.
        * ``channels.send_message`` — send the resolved template via a
          communication connector.
        * ``failure_analyzer.diagnose``, ``work_order_factory.create``,
          ``maintenance_scheduler.*`` — call registered domain services.
        * ``<category>.<capability>`` — find a connector by capability and
          call the method that backs it.
        """
        action = step.action

        if not action:
            return None

        self._check_required_inputs(step, context)

        # -- LLM reasoning step ----------------------------------------
        if action == "agent.reason":
            return await self._dispatch_llm(step, context)

        # -- Notification step -----------------------------------------
        if action == "channels.send_message":
            return await self._dispatch_notification(step, context)

        # -- Domain services -------------------------------------------
        parts = action.split(".", 1)
        service_name = parts[0]

        if service_name in self._services:
            return await self._dispatch_service(step, context)

        # -- Connector action ------------------------------------------
        return await self._dispatch_connector(step, context)

    async def _dispatch_llm(self, step: Step, context: WorkflowContext) -> Any:
        """Call the LLM with the step's resolved prompt."""
        if self._llm is None:
            raise WorkflowError(f"Step '{step.name}' requires an LLM but none is configured")

        # Imported here: shuangan.agent imports this module (the agent runs workflows).
        from shuangan.agent.prompts import render_for_llm

        # The prompt goes to the model provider: interpolated values must not
        # carry filesystem paths (document chunks and source fields render by
        # file name).
        resolved_prompt = context.resolve(step.prompt, render=render_for_llm)

        if self.sandbox:
            logger.info(
                "sandbox_llm",
                step=step.name,
                prompt_preview=resolved_prompt[:200],
            )
            return f"[SANDBOX] LLM response for: {resolved_prompt[:100]}"

        messages = [
            {"role": "system", "content": "You are a maintenance domain expert."},
            {"role": "user", "content": resolved_prompt},
        ]
        return await self._llm.complete(messages)

    async def _dispatch_notification(
        self,
        step: Step,
        context: WorkflowContext,
    ) -> Any:
        """Send a notification via a communication connector.

        The step's ``inputs`` dict should include a ``"channel"`` key
        with the recipient address (channel ID, chat ID, or email).
        Falls back to ``trigger.channel`` if not explicitly set.
        """
        resolved = context.resolve(step.template or step.prompt)

        # Resolve recipient from step inputs or trigger context
        resolved_inputs = {k: context.resolve_input_value(v) for k, v in step.inputs.items()}
        channel = resolved_inputs.get("channel", "")
        if not channel:
            channel = context.trigger.get("channel", "")

        if self.sandbox:
            logger.info(
                "sandbox_notification",
                step=step.name,
                message_preview=resolved[:200],
            )
            return {"sent": False, "sandbox": True, "message": resolved}

        connectors = self._registry.find_by_capability(Capability.SEND_MESSAGE)
        if not connectors:
            logger.warning("no_comms_connector", step=step.name)
            return {"sent": False, "error": "No communication connector available"}

        _, conn = connectors[0]
        await conn.send_message(channel, resolved)  # type: ignore[attr-defined]
        return {"sent": True, "channel": channel, "message": resolved}

    async def _dispatch_service(
        self,
        step: Step,
        context: WorkflowContext,
    ) -> Any:
        """Call a registered domain service method."""
        parts = step.action.split(".", 1)
        service_name = parts[0]
        method_name = parts[1] if len(parts) > 1 else ""

        service = self._services.get(service_name)
        if service is None:
            raise WorkflowError(f"Step '{step.name}': service '{service_name}' not registered")

        # Resolve inputs from template variables
        resolved_inputs = {k: context.resolve_input_value(v) for k, v in step.inputs.items()}

        if self.sandbox and self._is_write_action(step.action, step=step):
            logger.info(
                "sandbox_service",
                step=step.name,
                action=step.action,
                inputs=resolved_inputs,
            )
            return _sandbox_placeholder(step.action, resolved_inputs)

        method = getattr(service, method_name, None)
        if method is None:
            raise WorkflowError(
                f"Step '{step.name}': service '{service_name}' has no method '{method_name}'"
            )

        if inspect.iscoroutinefunction(method):
            return await method(**resolved_inputs)
        return method(**resolved_inputs)

    async def _dispatch_connector(
        self,
        step: Step,
        context: WorkflowContext,
    ) -> Any:
        """Call the connector method that backs the step's capability.

        The part of the action after the first dot names a
        :class:`Capability` (``cmms.read_assets``), not a method: the engine
        calls the method mapped to it in ``CAPABILITY_TO_METHOD``, which
        differs for a few capabilities (``iot.publish_message`` calls
        ``publish``).
        """
        parts = step.action.split(".", 1)
        capability_name = parts[1] if len(parts) > 1 else step.action

        # Resolve inputs
        resolved_inputs = {k: context.resolve_input_value(v) for k, v in step.inputs.items()}

        # Ahead of the capability check, so a write step no connector can
        # serve yet still returns its placeholder in a sandbox run.
        if self.sandbox and self._is_write_action(step.action, step=step):
            logger.info(
                "sandbox_connector",
                step=step.name,
                action=step.action,
                inputs=resolved_inputs,
            )
            return _sandbox_placeholder(step.action, resolved_inputs)

        try:
            capability = Capability(capability_name)
        except ValueError:
            raise WorkflowError(
                f"Step '{step.name}': unknown capability '{capability_name}' in action "
                f"'{step.action}'; connector actions must name a Capability value"
            ) from None

        connectors = self._registry.find_by_capability(capability)
        if not connectors:
            raise WorkflowError(f"Step '{step.name}': no connector with capability '{capability}'")

        # Imported here: shuangan.introspect loads the agent package, which
        # imports this module.
        from shuangan.introspect._methods import method_name_for

        method_name = method_name_for(capability) or capability.value
        conn_name, conn = connectors[0]
        method = getattr(conn, method_name, None)
        if method is None:
            raise WorkflowError(
                f"Step '{step.name}': connector '{conn_name}' has no method "
                f"'{method_name}' for capability '{capability}'"
            )

        if inspect.iscoroutinefunction(method):
            return await method(**resolved_inputs)
        return method(**resolved_inputs)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _check_required_inputs(step: Step, context: WorkflowContext) -> None:
        """Refuse to run a step whose required input is missing or blank.

        Raises:
            WorkflowError: Naming the input and its template, never a value.
        """
        for name in step.required_inputs:
            template = step.inputs.get(name)
            value = context.resolve_input_value(template)
            if value is None or (isinstance(value, str) and not value.strip()):
                raise WorkflowError(
                    f"Step '{step.name}' needs its '{name}' input ({template}), "
                    "which is missing or blank"
                )

    @staticmethod
    def _validate_workflow(workflow: Workflow) -> None:
        """Validate workflow step references before execution.

        Checks that every ``depends_on`` entry references an existing
        step name within the workflow, and that every ``required_inputs``
        name is one of the step's ``inputs``.

        Raises:
            WorkflowError: If any dependency or required-input reference is
                invalid.
        """
        step_names = set(workflow.step_names)
        for step in workflow.steps:
            # A bare string (("asset_id") without its comma) is read one
            # character at a time, so it fails this check too.
            if any(name not in step.inputs for name in step.required_inputs):
                raise WorkflowError(
                    f"Step '{step.name}' in workflow '{workflow.name}': required_inputs "
                    f"must be a tuple of its input names, {sorted(step.inputs)}"
                )
            for dep in step.depends_on:
                if dep not in step_names:
                    raise WorkflowError(
                        f"Step '{step.name}' depends on '{dep}' "
                        f"which does not exist in workflow '{workflow.name}'. "
                        f"Available steps: {sorted(step_names)}"
                    )

    @staticmethod
    def _is_write_action(action: str, *, step: Step | None = None) -> bool:
        """Return ``True`` if the action is a write/mutation operation.

        When the step defines ``is_write`` explicitly (``True`` or
        ``False``), that value is authoritative.  Otherwise, a keyword
        heuristic is used.

        The heuristic is deliberately biased to **over-gate**: a
        false-positive (a read wrongly gated) only yields a harmless sandbox
        no-op, whereas a false-negative (a real write not detected) is a
        sandbox escape — the connector would mutate live state during a
        sandbox run. Every write the framework knows about (the write members
        of :class:`~shuangan.connectors.capabilities.Capability`) MUST match a
        keyword here; ``tests/unit/test_workflow_engine.py`` locks that
        direction. A read whose name contains a write-like word (e.g.
        ``get_update_history``) is the acceptable cost — set ``is_write=False``
        on such a step to opt out.

        Write verbs match as case-insensitive substrings. ``set`` is matched
        after removing the nouns that contain it (``asset``, ``dataset``,
        ``offset``), which otherwise turned every asset read into a write.
        """
        if step is not None and step.is_write is not None:
            return step.is_write
        lowered = action.lower()
        if any(verb in lowered for verb in _WRITE_SUBSTRINGS):
            return True
        return "set" in _NOUNS_CONTAINING_SET.sub("", lowered)
