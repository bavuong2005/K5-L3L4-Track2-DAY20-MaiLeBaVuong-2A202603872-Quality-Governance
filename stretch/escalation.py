from datetime import timedelta, timezone

from lib.clock import parse_utc


def validate_raci(change_raci: dict) -> dict:
    """Nhận {vai_trò: "A"|"R"|"C"|"I"}. Trả {"valid": bool, "accountable": tên vai trò A hoặc None}.
    Hợp lệ khi có đúng một A và ít nhất một R.
    """
    accountables = [role for role, code in change_raci.items() if code == "A"]
    responsibles = [role for role, code in change_raci.items() if code == "R"]
    valid = len(accountables) == 1 and len(responsibles) >= 1
    return {
        "valid": valid,
        "accountable": accountables[0] if len(accountables) == 1 else None,
    }


def _find_severity_rule(charter: dict, severity: str) -> dict:
    escalation = charter.get("escalation")
    if isinstance(escalation, dict):
        rule = escalation.get(severity)
        if rule is not None:
            return rule
    elif isinstance(escalation, list):
        for row in escalation:
            if row.get("severity") == severity:
                return row
    raise ValueError(f"Severity không có trong charter: {severity}")


def _extract_consumers(charter: dict) -> list[tuple[str, set[str]]]:
    consumers = charter.get("consumers") or []
    result: list[tuple[str, set[str]]] = []
    if isinstance(consumers, dict):
        for cid, spec in consumers.items():
            cols = spec.get("columns", spec.get("reads", [])) if isinstance(spec, dict) else spec
            result.append((cid, set(cols or [])))
    elif isinstance(consumers, list):
        for item in consumers:
            cid = item.get("id") or item.get("consumer_id")
            cols = item.get("columns", item.get("reads", []))
            if cid:
                result.append((cid, set(cols or [])))
    return result


def escalation_decision(incident: dict, charter: dict) -> dict:
    """Áp charter cho một sự cố. Trả dict gồm:
    incident_id; decider và exception_approver theo severity; respond_by = detected_at + respond_minutes
    (ISO UTC, hậu tố Z); notify = id consumer đọc ít nhất một cột bị ảnh hưởng, sắp theo id;
    consulted = các vai trò "C" trong change_raci, sắp theo tên;
    evidence = ["results/gate.json", "results/ci/summary.json", "results/lineage/full/events.jsonl"].
    Severity không có trong charter thì báo ValueError.

    Khi bị kẹt, xem Track 5 Ngày 2 (charter) và Ngày 5 (leo thang).
    """
    severity = incident["severity"]
    rule = _find_severity_rule(charter, severity)

    detected_at = parse_utc(incident["detected_at"])
    respond_dt = (detected_at + timedelta(minutes=rule["respond_minutes"])).astimezone(timezone.utc)
    respond_by = respond_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    affected = set(incident.get("affected_columns") or incident.get("columns") or [])
    notify = sorted(
        cid for cid, cols in _extract_consumers(charter) if affected & cols
    )

    change_raci = charter.get("change_raci") or {}
    consulted = sorted(role for role, code in change_raci.items() if code == "C")

    return {
        "incident_id": incident.get("incident_id", incident.get("id")),
        "decider": rule["decider"],
        "exception_approver": rule["exception_approver"],
        "respond_by": respond_by,
        "notify": notify,
        "consulted": consulted,
        "evidence": [
            "results/gate.json",
            "results/ci/summary.json",
            "results/lineage/full/events.jsonl",
        ],
    }