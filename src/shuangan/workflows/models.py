"""Workflow data models — triggers, steps, results, and error policies.

This module defines all the building blocks for composing and executing
multi-step maintenance workflows.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import structlog

from shuangan._compat import StrEnum

if TYPE_CHECKING:
    from collections.abc import Callable

logger = structlog.get_logger(__name__)

# Sentinel returned by ``WorkflowContext._lookup`` when a placeholder
# references a name that is neither a trigger field nor a recorded step
# output.  Distinguishing "key absent" from "key present with value
# None" is essential — a step that legitimately returned ``None`` must
# not be confused with an unrun / skipped step.
_UNRESOLVED: Any = object()

_PLACEHOLDER_RE = re.compile(r"\{([^}]+)\}")


# ------------------------------------------------------------------
# Enums
# ------------------------------------------------------------------


class TriggerType(StrEnum):
    """Event types that can start a workflow."""

    ALARM = "alarm"
    SCHEDULE = "schedule"
    MANUAL = "manual"
    CONDITION = "condition"


class ErrorPolicy(StrEnum):
    """What to do when a step fails."""

    RETRY = "retry"
    SKIP = "skip"
    STOP = "stop"
    NOTIFY = "notify"


# ------------------------------------------------------------------
# Trigger
# ------------------------------------------------------------------


@dataclass
class Trigger:
    """Describes what event starts a workflow.

    Args:
        type: The kind of event (alarm, schedule, manual, condition).
        filter: Optional key-value filters to narrow matching events.
            For example ``{"severity": ["warning", "critical"]}`` means
            the workflow triggers only for those alarm severities.

    Example:
        ```python
        Trigger(type=TriggerType.ALARM, filter={"severity": ["critical"]})
        ```
    """

    type: TriggerType = TriggerType.MANUAL
    filter: dict[str, Any] = field(default_factory=dict)

    def matches(self, event: dict[str, Any]) -> bool:
        """Return True if *event* satisfies this trigger's filter.

        Each key in ``self.filter`` must be present in *event* and the
        event value must be contained in the filter's list of allowed
        values.  If **no filter** is set, every event matches.
        """
        for key, allowed in self.filter.items():
            value = event.get(key)
            if isinstance(allowed, list):
                if value not in allowed:
                    return False
            elif value != allowed:
                return False
        return True


# ------------------------------------------------------------------
# Guard condition
# ------------------------------------------------------------------


@dataclass
class GuardCondition:
    """A condition evaluated between steps to decide whether to proceed.

    Args:
        check: Callable that receives the current
            :class:`WorkflowContext` dict and returns ``True`` to proceed
            or ``False`` to skip the guarded step.
        description: Human-readable explanation of the guard.

    Example:
        ```python
        GuardCondition(
            check=lambda ctx: ctx.get("diagnose", {}).get("confidence") == "high",
            description="Only proceed if diagnosis confidence is high",
        )
        ```
    """

    check: Callable[[dict[str, Any]], bool] = field(default=lambda _ctx: True)
    description: str = ""


# ------------------------------------------------------------------
# Step
# ------------------------------------------------------------------


@dataclass
class Step:
    """A single step within a :class:`Workflow`.

    Each step maps to an action (a connector method, domain service call,
    or LLM reasoning invocation) and may carry a prompt template for
    LLM-powered steps.

    Args:
        name: Short identifier for the step (e.g. ``"diagnose_rules"``).
        action: Dot-path to the action (e.g. ``"cmms.read_work_orders"``).
        description: Human-readable explanation of what this step does.
        prompt: Optional prompt template for ``agent.reason`` steps.
            Placeholders in ``{step_name}`` format reference outputs
            from prior steps.
        template: Optional message template for notification steps.
        depends_on: List of step names whose output this step requires.
        on_error: What to do if this step fails.
        retries: Number of retry attempts (only meaningful when
            ``on_error`` is :attr:`ErrorPolicy.RETRY`).
        guard: Optional guard condition — if it returns ``False`` the
            step is skipped.
        timeout_seconds: Optional per-step timeout.
        inputs: Explicit input mappings using template variables, e.g.
            ``{"asset_id": "{trigger.asset_id}"}``.
        required_inputs: Names of ``inputs`` that must resolve to a value
            before the action runs. One that resolves to ``None`` (its
            placeholder does not resolve) or to a blank string fails the
            step under ``on_error``. Use it for an input whose absence would
            change what the action means: ``read_spare_parts`` reads an
            empty ``asset_id`` as no filter, so an asset-scoped step without
            it would return the whole inventory. Give such an input a bare
            placeholder (``"{trigger.asset_id}"``): a template with text
            around its placeholder keeps that text when the placeholder does
            not resolve, so it counts as present. Each name must be a key of
            ``inputs``.

    Example:
        ```python
        Step(
            "diagnose_rules",
            action="failure_analyzer.diagnose",
            description="Rule-based diagnosis using failure taxonomy",
            on_error=ErrorPolicy.RETRY,
            retries=2,
        )
        ```
    """

    name: str
    action: str = ""
    description: str = ""
    prompt: str = ""
    template: str = ""
    depends_on: list[str] = field(default_factory=list)
    on_error: ErrorPolicy = ErrorPolicy.STOP
    retries: int = 0
    guard: GuardCondition | None = None
    timeout_seconds: float | None = None
    inputs: dict[str, Any] = field(default_factory=dict)
    is_write: bool | None = None
    required_inputs: tuple[str, ...] = ()


# ------------------------------------------------------------------
# Workflow
# ------------------------------------------------------------------


@dataclass
class Workflow:
    """A named, trigger-driven sequence of :class:`Step` objects.

    Workflows define the complete pipeline for a maintenance process —
    from trigger event to final notification.

    Args:
        name: Human-readable workflow name.
        description: What this workflow does.
        trigger: Trigger specification or simple event-type string.
        steps: Ordered list of steps to execute.

    Example:
        ```python
        from shuangan.workflows import Step, Workflow, Trigger, TriggerType

        predictive = Workflow(
            name="Predictive Maintenance",
            trigger=Trigger(type=TriggerType.ALARM),
            steps=[
                Step("diagnose", action="failure_analyzer.diagnose"),
                Step("create_wo", action="work_order_factory.create"),
            ],
        )
        ```
    """

    name: str
    description: str = ""
    trigger: Trigger | str = ""
    steps: list[Step] = field(default_factory=list)

    @property
    def step_names(self) -> list[str]:
        """Return the ordered list of step names."""
        return [s.name for s in self.steps]

    def get_step(self, name: str) -> Step | None:
        """Look up a step by name, or ``None`` if not found."""
        for step in self.steps:
            if step.name == name:
                return step
        return None


# ------------------------------------------------------------------
# Execution results
# ------------------------------------------------------------------


@dataclass
class StepResult:
    """Outcome of a single step execution.

    ``success`` and ``error`` are independent. A step that failed under
    :attr:`ErrorPolicy.SKIP` is ``skipped`` with ``success=True``, since the
    workflow carries on, and keeps its ``error``. A step whose guard
    returned ``False`` is ``skipped`` with no ``error``.

    Args:
        step_name: Name of the step that produced this result.
        output: Arbitrary output data returned by the step action.
        success: ``False`` if the step failed under a policy that counts
            the failure (``STOP``, ``NOTIFY``, ``RETRY`` out of retries).
        error: Why the step failed or, on a skipped step, the error that
            caused the skip (a ``SKIP``-policy failure, or a guard that
            raised). ``None`` if the step ran or its guard returned ``False``.
        duration_ms: Wall-clock time in milliseconds.
        skipped: Whether the step was skipped (guard or error policy).
    """

    step_name: str
    output: Any = None
    success: bool = True
    error: str | None = None
    duration_ms: float = 0.0
    skipped: bool = False

    @property
    def name(self) -> str:
        """Alias for :attr:`step_name` (used by examples)."""
        return self.step_name


@dataclass
class WorkflowResult:
    """Outcome of a full workflow execution.

    Args:
        workflow_name: Name of the workflow.
        trigger_event: The event dict that started the workflow.
        step_results: Results for every step executed.
        success: ``True`` if all steps completed without fatal error.
        duration_ms: Total wall-clock time in milliseconds.
    """

    workflow_name: str
    trigger_event: dict[str, Any] = field(default_factory=dict)
    step_results: list[StepResult] = field(default_factory=list)
    success: bool = True
    duration_ms: float = 0.0

    @property
    def steps(self) -> list[StepResult]:
        """Alias for :attr:`step_results` (used by examples)."""
        return self.step_results

    @property
    def duration_seconds(self) -> float:
        """Duration in seconds (convenience wrapper over :attr:`duration_ms`)."""
        return self.duration_ms / 1000.0


# ------------------------------------------------------------------
# Workflow context (used by the engine)
# ------------------------------------------------------------------


def _render_str(value: Any, field_name: str | None) -> str:
    """Default renderer for :meth:`WorkflowContext.resolve`: ``str(value)``."""
    return str(value)


class WorkflowContext:
    """Mutable bag of data passed through a workflow execution.

    Stores the trigger event and the output of every completed step,
    keyed by step name.  Two template-resolution methods are provided:

    * :meth:`resolve` — interpolate ``{step_name}`` and
      ``{step_name.field}`` placeholders into a string.  Used for
      free-text fields like :attr:`Step.prompt` and
      :attr:`Step.template` where the result must be a string.
    * :meth:`resolve_input_value` — like :meth:`resolve`, but when the
      entire template is a single ``{key}`` placeholder, return the
      referenced raw value (object, dict, list) instead of its ``str``
      repr.  Used by the engine for :attr:`Step.inputs`, so workflow
      steps can pass complex outputs (e.g. a ``WorkOrder`` instance
      from a factory) downstream without coercion.
    """

    def __init__(self, trigger_event: dict[str, Any] | None = None) -> None:
        self._trigger: dict[str, Any] = trigger_event or {}
        self._steps: dict[str, Any] = {}
        self._failed_steps: set[str] = set()

    # -- mutation ---------------------------------------------------

    def set_step_output(self, step_name: str, output: Any) -> None:
        """Record the output of a completed step."""
        self._steps[step_name] = output

    def mark_step_failed(self, step_name: str) -> None:
        """Record that *step_name* failed, so it has no output.

        :meth:`resolve` then renders the step's placeholders as
        ``[step_name failed]`` instead of leaving them verbatim.
        """
        self._failed_steps.add(step_name)

    # -- read -------------------------------------------------------

    @property
    def trigger(self) -> dict[str, Any]:
        """The trigger event that started the workflow."""
        return self._trigger

    @property
    def steps(self) -> dict[str, Any]:
        """All step outputs collected so far."""
        return dict(self._steps)

    def get(self, key: str, default: Any = None) -> Any:
        """Look up a value by step name, or return *default*."""
        return self._steps.get(key, default)

    def as_dict(self) -> dict[str, Any]:
        """Flat dict with ``trigger`` and all step outputs."""
        return {"trigger": self._trigger, **self._steps}

    # -- template resolution ----------------------------------------

    def _lookup(self, expr: str) -> Any:
        """Resolve a placeholder expression against trigger + step outputs.

        Returns the raw value when found, or the :data:`_UNRESOLVED`
        sentinel when the referenced name is absent.  Distinguishing
        "absent" from "present with value ``None``" is the whole point —
        a step that legitimately returned ``None`` is a different
        situation from an unrun / skipped step, and downstream code
        must be able to tell the two apart.

        Supports ``trigger``, ``trigger.field``, ``step_name`` and
        ``step_name.field`` expressions.  Field access works on dicts
        (via key) and on objects (via attribute).
        """
        parts = expr.split(".", 1)
        root = parts[0]

        if root == "trigger":
            if len(parts) == 1:
                return self._trigger
            field_name = parts[1]
            if field_name in self._trigger:
                return self._trigger[field_name]
            return _UNRESOLVED

        if root not in self._steps:
            return _UNRESOLVED
        value = self._steps[root]

        if len(parts) == 1:
            return value

        # Nested access: dict key or attribute.
        field_name = parts[1]
        if isinstance(value, dict):
            if field_name in value:
                return value[field_name]
            return _UNRESOLVED
        if hasattr(value, field_name):
            return getattr(value, field_name)
        return _UNRESOLVED

    def resolve(
        self, template: str, render: Callable[[Any, str | None], str] = _render_str
    ) -> str:
        """Interpolate ``{key}`` placeholders in *template*, returning a string.

        Supported patterns:

        * ``{trigger.field}`` — value from the trigger event.
        * ``{step_name}`` — full output of a prior step (str-coerced).
        * ``{step_name.field}`` — nested field access (dict or object).

        Each resolved value is turned into text by ``render(value, field)``,
        where *field* is the field name the placeholder read (``"source"``
        for ``{find_doc.source}``) or ``None`` for a whole step output or the
        whole trigger. The default is ``str(value)``. The engine passes an
        LLM-safe renderer for ``agent.reason`` prompts, so step outputs reach
        the model without filesystem paths.

        Unresolved placeholders are left as-is so the missing
        substitution is visible in the rendered string, and a structured
        warning is logged at the call site.

        A placeholder naming a step that failed (see
        :meth:`mark_step_failed`) renders as ``[step_name failed]``
        instead. The reader of a notification or prompt learns that the
        data is missing because the step failed: a verbatim
        ``{check_spare_parts}`` reads as a template typo, and a bare
        "unavailable" after "Spare Parts:" reads as out of stock. The
        error text itself stays on the step's ``StepResult.error``.
        Steps whose guard returned ``False`` keep the verbatim placeholder;
        a guard that raised marks its step failed.
        """

        def _replacer(match: re.Match[str]) -> str:
            expr = match.group(1)
            value = self._lookup(expr)
            if value is _UNRESOLVED:
                step_name = expr.split(".", 1)[0]
                if step_name in self._failed_steps:
                    return f"[{step_name} failed]"
                logger.warning("template_unresolved", expression=expr)
                return match.group(0)
            _, _, field_name = expr.partition(".")
            return render(value, field_name or None)

        return _PLACEHOLDER_RE.sub(_replacer, template)

    def resolve_input_value(self, template: Any) -> Any:
        """Resolve a step-input value, preserving raw object types.

        When *template* is a string whose entire value is a single
        ``{key}`` placeholder, return the referenced raw value (object,
        dict, list, …) rather than its ``str`` repr.  This lets steps
        pass complex outputs downstream — e.g. a ``WorkOrder`` produced
        by ``work_order_factory.create`` can flow into
        ``cmms.create_work_order(work_order=…)`` without coercion.

        For templates with text surrounding the placeholder (or
        multiple placeholders), fall back to :meth:`resolve` so the
        result is a fully interpolated string — matching the existing
        behaviour for prompt and template fields.

        When the referenced placeholder is absent (the step was
        skipped, never ran, or the field does not exist), this method
        returns ``None`` rather than the literal template string.  An
        explicit ``None`` is far safer than a silent str-coercion of
        ``"{generate_work_order}"`` into a downstream kwarg; it lets
        connectors fail loudly with a clear type error instead of
        receiving a meaningless string.  A structured warning is logged
        with the unresolved expression so the failure is observable.

        Non-string values are returned as-is so callers that already
        pass raw objects in ``Step.inputs`` are not surprised.
        """
        if not isinstance(template, str):
            return template

        match = _PLACEHOLDER_RE.fullmatch(template)
        if match is None:
            return self.resolve(template)

        expr = match.group(1)
        value = self._lookup(expr)
        if value is _UNRESOLVED:
            logger.warning("input_unresolved", expression=expr)
            return None
        return value


__all__ = [
    "ErrorPolicy",
    "GuardCondition",
    "Step",
    "StepResult",
    "Trigger",
    "TriggerType",
    "Workflow",
    "WorkflowContext",
    "WorkflowResult",
]
