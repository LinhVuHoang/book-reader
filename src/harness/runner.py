from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

from config import settings
from src.generator.gemini_client import (
    ConfigError as GeneratorConfigError,
    LlmError as GeneratorLlmError,
    LlmClient,
)

from .errors import (
    AmbiguousBookError,
    BudgetExceededError,
    EvaluatorError,
    HarnessError,
    LlmError,
    ToolError,
)
from .evaluator import evaluate_ingest, evaluate_library, evaluate_read
from .generator import generate_ingest, generate_library, generate_read
from .llm import BudgetedLlm, CallBudget, build_llms
from .planner import plan_ingest, plan_library, plan_read
from .readonly import ReadOnlyRepo
from .schemas import (
    EvaluationReport,
    GeneratorOutput,
    HarnessEvent,
    HarnessResult,
    IngestPlan,
    LibraryPlan,
    ReadPlan,
)
from .tool_client import DirectToolClient, ToolClient

logger = logging.getLogger(__name__)


@dataclass
class HarnessDeps:
    tools: ToolClient | None = None
    repo: ReadOnlyRepo | None = None
    planner_llm: LlmClient | None = None
    generator_llm: LlmClient | None = None
    evaluator_llm: LlmClient | None = None
    budget: CallBudget | None = None


EventHook = Callable[[HarnessEvent], None]


def _emit(
    events: list[HarnessEvent],
    on_event: EventHook | None,
    stage: str,
    round_number: int,
    message: str,
) -> None:
    event = HarnessEvent(stage=stage, round=round_number, message=message)
    events.append(event)
    if on_event is not None:
        on_event(event)


def _tools(deps: HarnessDeps | None) -> ToolClient:
    if deps is not None and deps.tools is not None:
        return deps.tools
    return DirectToolClient()


def _repo(deps: HarnessDeps | None) -> ReadOnlyRepo:
    if deps is not None and deps.repo is not None:
        return deps.repo
    return ReadOnlyRepo()


def _budget(deps: HarnessDeps | None) -> CallBudget:
    if deps is not None and deps.budget is not None:
        return deps.budget
    return CallBudget(settings.HARNESS_MAX_LLM_CALLS)


def _llms(
    deps: HarnessDeps | None, budget: CallBudget
) -> tuple[LlmClient, LlmClient, LlmClient]:
    provided = None
    if deps is not None and all(
        llm is not None
        for llm in (deps.planner_llm, deps.generator_llm, deps.evaluator_llm)
    ):
        provided = (deps.planner_llm, deps.generator_llm, deps.evaluator_llm)
    if provided is None:
        built = build_llms()
        provided = (
            deps.planner_llm if deps and deps.planner_llm else built.planner_llm,
            deps.generator_llm if deps and deps.generator_llm else built.generator_llm,
            deps.evaluator_llm if deps and deps.evaluator_llm else built.evaluator_llm,
        )
    planner, generator, evaluator = provided
    return (
        BudgetedLlm(planner, budget),
        BudgetedLlm(generator, budget),
        BudgetedLlm(evaluator, budget),
    )


def _seconds(started: float) -> float:
    return round(time.perf_counter() - started, 3)


def _result(
    *,
    flow: str,
    status: str,
    plan: Any = None,
    output: GeneratorOutput | None = None,
    report: EvaluationReport | None = None,
    rounds: int = 0,
    answer: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
    candidates: list[dict[str, Any]] | None = None,
    stats: dict[str, Any] | None = None,
    events: list[HarnessEvent] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    details: dict[str, Any] | None = None,
) -> HarnessResult:
    return HarnessResult(
        flow=flow,
        status=status,  # type: ignore[arg-type]
        error_code=error_code,
        error_message=error_message,
        details=details,
        plan=plan.model_dump() if plan is not None else None,
        generator=output.model_dump() if output is not None else None,
        evaluation=report.model_dump() if report is not None else None,
        rounds=rounds,
        answer=answer,
        warnings=list(warnings or []),
        candidates=list(candidates or []),
        stats=stats or {},
        events=list(events or []),
    )


def _rejected(
    *,
    flow: str,
    exc: HarnessError,
    events: list[HarnessEvent],
    stats: dict[str, Any],
) -> HarnessResult:
    candidates = list((exc.details or {}).get("candidates") or [])
    logger.warning(
        "harness run rejected flow=%s code=%s", flow, exc.code
    )
    return _result(
        flow=flow,
        status="rejected",
        events=events,
        stats=stats,
        candidates=candidates,
        error_code=exc.code,
        error_message=exc.message,
        details=exc.details,
    )


def _error(
    *,
    flow: str,
    exc: Exception,
    events: list[HarnessEvent],
    stats: dict[str, Any],
    plan: Any = None,
    output: GeneratorOutput | None = None,
    report: EvaluationReport | None = None,
    rounds: int = 0,
) -> HarnessResult:
    details: dict[str, Any] | None = None
    if isinstance(exc, ToolError):
        status = "error"
        code = "tool_error"
        message = exc.message
        details = {"error_code": (exc.details or {}).get("error_code")}
    elif isinstance(exc, GeneratorConfigError):
        status, code = "error", "config_error"
        message = "The Gemini API key is missing or invalid."
    elif isinstance(exc, (GeneratorLlmError, LlmError)):
        status, code = "error", "llm_error"
        message = "The Gemini call failed."
    elif isinstance(exc, BudgetExceededError):
        status, code = "error", "budget_exceeded"
        message = exc.message
    elif isinstance(exc, EvaluatorError):
        status, code = "error", "evaluator_error"
        message = exc.message
    elif isinstance(exc, HarnessError):
        status, code, message = "error", exc.code, exc.message
        details = exc.details
    else:
        logger.exception(
            "harness unexpected error flow=%s error_type=%s",
            flow,
            type(exc).__name__,
        )
        status, code = "error", "internal_error"
        message = "The harness hit an unexpected error."

    if code != "internal_error":
        logger.warning("harness run error flow=%s code=%s", flow, code)

    return _result(
        flow=flow,
        status=status,
        plan=plan,
        output=output,
        report=report,
        rounds=rounds,
        events=events,
        stats=stats,
        error_code=code,
        error_message=message,
        details=details,
    )


def _failed_checks(report: EvaluationReport) -> str:
    return ",".join(
        check.name for check in report.checks if not check.passed
    )


def run_library(
    title_contains: str | None = None,
    only_completed: bool = False,
    *,
    deps: HarnessDeps | None = None,
    on_event: EventHook | None = None,
) -> HarnessResult:
    started = time.perf_counter()
    tools = _tools(deps)
    repo = _repo(deps)
    start_calls = tools.calls
    events: list[HarnessEvent] = []

    def stats(rounds: int) -> dict[str, Any]:
        return {
            "tool_calls": tools.calls - start_calls,
            "llm_calls": 0,
            "rounds": rounds,
            "seconds": _seconds(started),
        }

    try:
        plan = plan_library(title_contains, only_completed)
    except HarnessError as exc:
        return _rejected(flow="library", exc=exc, events=events, stats=stats(0))

    _emit(events, on_event, "planner", 0, "Library plan is ready.")
    logger.info("harness plan ready flow=library")

    max_rounds = max(1, int(settings.HARNESS_MAX_ROUNDS))
    output = None
    report = None
    rounds = 0
    try:
        for round_number in range(1, max_rounds + 1):
            rounds = round_number
            _emit(events, on_event, "generator", round_number, "Listing books.")
            output = generate_library(plan, tools)
            _emit(
                events,
                on_event,
                "evaluator",
                round_number,
                "Checking the book list.",
            )
            report = evaluate_library(plan, output, repo)
            logger.info(
                "harness evaluation finished flow=library passed=%s failed_checks=%s",
                report.passed,
                _failed_checks(report),
            )
            if report.passed or not report.repairable:
                break
    except Exception as exc:  # noqa: BLE001
        return _error(
            flow="library",
            exc=exc,
            events=events,
            stats=stats(rounds),
            plan=plan,
            output=output,
            report=report,
            rounds=rounds,
        )

    status = "passed" if report is not None and report.passed else "failed"
    warnings = list(output.warnings) if output is not None else []
    if status == "failed":
        warnings.append("This answer is not verified.")
    answer = {
        "count": output.count,
        "truncated": output.truncated,
        "books": output.books,
    }
    logger.info(
        "harness run done flow=library status=%s books=%d rounds=%d",
        status,
        output.count,
        rounds,
    )
    return _result(
        flow="library",
        status=status,
        plan=plan,
        output=output,
        report=report,
        rounds=rounds,
        answer=answer,
        warnings=warnings,
        stats=stats(rounds),
        events=events,
    )


def run_ingest(
    file_name: str,
    title: str | None = None,
    *,
    deps: HarnessDeps | None = None,
    on_event: EventHook | None = None,
) -> HarnessResult:
    started = time.perf_counter()
    logger.info("harness run started flow=ingest")
    tools = _tools(deps)
    repo = _repo(deps)
    start_calls = tools.calls
    events: list[HarnessEvent] = []

    def stats(rounds: int) -> dict[str, Any]:
        return {
            "tool_calls": tools.calls - start_calls,
            "llm_calls": 0,
            "rounds": rounds,
            "seconds": _seconds(started),
        }

    try:
        plan = plan_ingest(file_name, title, repo=repo)
    except HarnessError as exc:
        return _rejected(flow="ingest", exc=exc, events=events, stats=stats(0))

    _emit(events, on_event, "planner", 0, "PDF plan is ready.")
    logger.info(
        "harness plan ready flow=ingest pages=%d ocr=%d",
        plan.total_pages,
        plan.estimated_ocr_pages,
    )

    output = None
    report = None
    try:
        _emit(events, on_event, "generator", 1, "Ingesting the PDF.")
        output = generate_ingest(plan, tools, repo)
        _emit(events, on_event, "evaluator", 1, "Checking database integrity.")
        report = evaluate_ingest(plan, output, repo)
        logger.info(
            "harness evaluation finished flow=ingest passed=%s failed_checks=%s",
            report.passed,
            _failed_checks(report),
        )
    except Exception as exc:  # noqa: BLE001
        return _error(
            flow="ingest",
            exc=exc,
            events=events,
            stats=stats(0),
            plan=plan,
            output=output,
        )

    if not output.ok:
        result = _result(
            flow="ingest",
            status="error",
            plan=plan,
            output=output,
            report=report,
            rounds=1,
            events=events,
            stats=stats(1),
            error_code="tool_error",
            error_message="The ingest_book tool failed.",
            details={"error_code": output.error_code},
        )
        logger.warning(
            "harness run error flow=ingest code=%s", output.error_code
        )
        return result

    status = "passed" if report.passed else "failed"
    result = output.tool_result or {}
    answer = {
        "book": result.get("book"),
        "pages": result.get("pages"),
        "mean_ocr_confidence": result.get("mean_ocr_confidence"),
    }
    logger.info(
        "harness run done flow=ingest status=%s pages=%d",
        status,
        plan.total_pages,
    )
    return _result(
        flow="ingest",
        status=status,
        plan=plan,
        output=output,
        report=report,
        rounds=1,
        answer=answer,
        warnings=output.warnings,
        stats=stats(1),
        events=events,
    )


def _read_answer(plan: ReadPlan, output: GeneratorOutput) -> dict[str, Any]:
    answer = {
        "intent": plan.intent,
        "book": {"book_id": plan.book.book_id, "title": plan.book.title},
        "start_page": plan.start_page,
        "end_page": plan.end_page,
        "truncated": output.truncated,
        "next_page": output.next_page,
    }
    if plan.intent == "get_content":
        answer["content"] = output.content
    else:
        answer["summary"] = output.final_text
    return answer


def run_read(
    request: str,
    *,
    book_id: int | None = None,
    deps: HarnessDeps | None = None,
    on_event: EventHook | None = None,
) -> HarnessResult:
    started = time.perf_counter()
    logger.info("harness run started flow=read")
    tools = _tools(deps)
    repo = _repo(deps)
    budget = _budget(deps)
    start_calls = tools.calls
    events: list[HarnessEvent] = []

    def stats(rounds: int) -> dict[str, Any]:
        return {
            "tool_calls": tools.calls - start_calls,
            "llm_calls": budget.calls,
            "rounds": rounds,
            "seconds": _seconds(started),
        }

    try:
        planner_llm, generator_llm, evaluator_llm = _llms(deps, budget)
    except (GeneratorConfigError, GeneratorLlmError) as exc:
        return _error(
            flow="read", exc=exc, events=events, stats=stats(0)
        )

    try:
        plan = plan_read(
            request,
            planner_llm,
            tools,
            repo,
            book_id=book_id,
        )
    except HarnessError as exc:
        return _rejected(flow="read", exc=exc, events=events, stats=stats(0))
    except (GeneratorConfigError, GeneratorLlmError) as exc:
        return _error(flow="read", exc=exc, events=events, stats=stats(0))

    _emit(events, on_event, "planner", 0, "Read plan is ready.")
    logger.info(
        "harness plan ready flow=read intent=%s batches=%d estimated_llm_calls=%d",
        plan.intent,
        len(plan.batches),
        plan.estimated_llm_calls,
    )

    max_rounds = max(1, int(settings.HARNESS_MAX_ROUNDS))
    output = None
    report = None
    rounds = 0
    feedback = None
    previous = None
    try:
        for round_number in range(1, max_rounds + 1):
            rounds = round_number
            _emit(events, on_event, "generator", round_number, "Reading pages.")
            output = generate_read(
                plan,
                tools,
                generator_llm,
                previous=previous,
                redo=feedback,
            )
            _emit(
                events,
                on_event,
                "evaluator",
                round_number,
                "Checking the result.",
            )
            report = evaluate_read(plan, output, repo, evaluator_llm)
            logger.info(
                "harness evaluation finished flow=read passed=%s failed_checks=%s",
                report.passed,
                _failed_checks(report),
            )
            if report.passed or not report.repairable:
                break
            if round_number >= max_rounds:
                break
            feedback = report.feedback
            previous = output
    except Exception as exc:  # noqa: BLE001
        return _error(
            flow="read",
            exc=exc,
            events=events,
            stats=stats(rounds),
            plan=plan,
            output=output,
            report=report,
            rounds=rounds,
        )

    status = "passed" if report is not None and report.passed else "failed"
    warnings = list(output.warnings) if output is not None else []
    if status == "failed":
        warnings.append("This answer is not verified.")
    logger.info(
        "harness run done flow=read status=%s rounds=%d llm_calls=%d",
        status,
        rounds,
        budget.calls,
    )
    return _result(
        flow="read",
        status=status,
        plan=plan,
        output=output,
        report=report,
        rounds=rounds,
        answer=_read_answer(plan, output) if output is not None else None,
        warnings=warnings,
        stats=stats(rounds),
        events=events,
    )
