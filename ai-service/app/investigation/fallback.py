"""Deterministic, non-LLM fallback investigation.

Used whenever no LLM provider is configured, the provider fails (timeout,
rate limit, network, missing key), or the provider's response fails schema
validation. Built entirely from structured evidence with fixed templates -
no network call, no model, fully reproducible. InvestigationResult.generated_by
is set to "fallback" by the caller and investigation_notes says so explicitly
here as well, so a client can never mistake this for an LLM-generated result.
"""
from __future__ import annotations

from app.investigation.evidence import InvestigationContext
from app.investigation.schema import EvidenceType, InvestigationEvidenceItem, LLMInvestigationPayload, RootCauseHypothesis

_MAX_HEALTHY_ERROR_RATE = 0.05


def build_fallback_investigation(context: InvestigationContext) -> LLMInvestigationPayload:
    incident = context.incident
    prediction = context.ml_prediction

    if prediction is not None:
        root_cause = RootCauseHypothesis(
            service=prediction.root_cause,
            confidence=prediction.confidence,
            reasoning=(
                f"The Step 6 classifier ranked {prediction.root_cause} highest "
                f"(probability {prediction.confidence}) given the evidence below. "
                "This is a model output, not a proven cause."
            ),
        )
    else:
        root_cause = RootCauseHypothesis(
            service="unknown",
            confidence=0.0,
            reasoning="No trained ML model was available; there is not enough structured "
                      "evidence for this deterministic fallback to propose a hypothesis.",
        )

    evidence: list[InvestigationEvidenceItem] = [
        InvestigationEvidenceItem(
            type=EvidenceType.OBSERVED,
            signal="incident",
            value=incident.incident_type,
            interpretation=f"Step 5 detected a {incident.incident_type} incident on "
                            f"{incident.affected_service} at {incident.detected_at} "
                            f"(severity {incident.severity}, status {incident.status}).",
        )
    ]
    for item in incident.evidence:
        evidence.append(InvestigationEvidenceItem(
            type=EvidenceType.OBSERVED, signal=item.signal, value=str(item.value),
            interpretation=item.details,
        ))
    if prediction is not None:
        for candidate in prediction.ranked_candidates:
            evidence.append(InvestigationEvidenceItem(
                type=EvidenceType.ML_PREDICTION, signal=f"root_cause_probability[{candidate.service}]",
                value=str(candidate.probability),
                interpretation="Step 6 classifier output; a learned correlation, not a causal proof.",
            ))

    own_event_ids = {item.event_id for item in incident.evidence if item.event_id}
    for item in context.recent_events:
        if item.event_id not in own_event_ids:
            evidence.append(InvestigationEvidenceItem(
                type=EvidenceType.OBSERVED, signal=item.signal, value=str(item.value),
                interpretation=f"Correlated backend event {item.event_id}: {item.details}",
            ))

    contradicting: list[str] = []
    if prediction is not None and context.prometheus_metrics:
        top_metrics = context.prometheus_metrics.get(prediction.root_cause)
        if top_metrics and top_metrics.get("available") in (True, None) \
                and top_metrics.get("error_rate", 0.0) <= _MAX_HEALTHY_ERROR_RATE:
            contradicting.append(
                f"Live telemetry taken at investigation time shows {prediction.root_cause} "
                f"with error_rate={top_metrics.get('error_rate')} and available="
                f"{top_metrics.get('available')}, which does not show obvious current distress - "
                "this may mean the issue already recovered, or that the root cause is not "
                "visible in this service's own request metrics."
            )

    missing: list[str] = []
    if context.prometheus_error:
        missing.append(f"Live Prometheus telemetry was unavailable at investigation time: {context.prometheus_error}")
    if prediction is None:
        missing.append("No trained Step 6 model was available to produce a root-cause prediction.")
    if context.related_evidence_error:
        missing.append(context.related_evidence_error)
    missing.append(
        "The investigation agent has no live Kafka consumer; only events already attached "
        "to this incident and correlation-matched backend incidents are available, "
        "not a full recent event history. Related event counts can be truncated by evidence retention."
    )
    missing.append("No deployment, configuration-change, or release history is available in this system.")

    checks = [f"Review {incident.affected_service}'s recent logs and configuration around {incident.detected_at}."]
    if prediction is not None and prediction.root_cause != incident.affected_service:
        checks.append(f"Review {prediction.root_cause}'s recent logs and health, since the ML model "
                       f"ranked it above the incident's own affected_service ({incident.affected_service}).")
    if incident.downstream_service:
        checks.append(f"Review the {incident.downstream_service} dependency call path from "
                       f"{incident.affected_service}.")
    checks.append("Confirm whether the incident is still OPEN and re-check telemetry after recovery.")

    actions = [
        "Do not apply remediation automatically; this is an investigative hypothesis, not a "
        "confirmed diagnosis.",
        f"If {root_cause.service} is confirmed as the cause, follow standard incident response "
        "for that service (escalate to its owning team, check recent changes).",
    ]

    return LLMInvestigationPayload(
        summary=f"{incident.incident_type} incident on {incident.affected_service} "
                f"(severity {incident.severity}, status {incident.status}). "
                "This is a deterministic, evidence-only summary; no language model was used.",
        likely_root_cause=root_cause,
        timeline=_build_timeline(context),
        evidence=evidence,
        contradicting_evidence=contradicting,
        missing_evidence=missing,
        recommended_checks=checks,
        recommended_actions=actions,
        investigation_notes=(
            "This is a DETERMINISTIC FALLBACK investigation generated directly from structured "
            "evidence without a language model. It ran because no LLM provider was configured "
            "or the LLM call/response failed validation - see the API response's 'generated_by' "
            "and 'provider' fields."
        ),
    )


def _build_timeline(context: InvestigationContext) -> list[str]:
    incident = context.incident
    timeline = [f"{incident.detected_at}: incident detected as {incident.incident_type} "
                f"on {incident.affected_service} (severity {incident.severity})."]
    for item in sorted(incident.evidence, key=lambda e: e.timestamp):
        timeline.append(f"{item.timestamp}: {item.signal}={item.value} (threshold {item.threshold}).")
    if incident.resolved_at:
        timeline.append(f"{incident.resolved_at}: incident marked RESOLVED.")
    else:
        timeline.append(f"{incident.updated_at}: incident last updated; status still {incident.status}.")
    return timeline
