"""S11: lineage cấp orchestrator. Mô phỏng sự kiện mà provider OpenLineage của Airflow 3 phát ra.

Một DAG run có job tên dag_id, jobType DAG. Mỗi task có job tên "{dag_id}.{task_id}", jobType TASK,
và facet parent trỏ về DAG run (root cũng là DAG run). Nhờ đó Marquez/DataHub nối task với DAG.
Hằng số và hàm kiểm nằm ở stretch/ol_facets.py; runId dùng lib.clock.run_id(batch, job).
"""

from collections import defaultdict
from datetime import timedelta, timezone

from lib.clock import parse_utc, run_id
from lib.runevent import NAMESPACE
from stretch.ol_facets import PRODUCER

_RUN_EVENT_SCHEMA = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent"
_PARENT_FACET_SCHEMA = "https://openlineage.io/spec/facets/1-2-0/ParentRunFacet.json#/$defs/ParentRunFacet"
_JOB_TYPE_FACET_SCHEMA = "https://openlineage.io/spec/facets/2-0-4/JobTypeJobFacet.json#/$defs/JobTypeJobFacet"


def _fmt_utc(dt) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dataset(name: str) -> dict:
    return {"namespace": NAMESPACE, "name": name, "facets": {}}


def _job_type_facet(job_type: str) -> dict:
    return {
        "_producer": PRODUCER,
        "_schemaURL": _JOB_TYPE_FACET_SCHEMA,
        "processingType": "BATCH",
        "integration": "AIRFLOW",
        "jobType": job_type,
    }


def _parent_facet(dag_id: str, dag_run_id: str) -> dict:
    return {
        "_producer": PRODUCER,
        "_schemaURL": _PARENT_FACET_SCHEMA,
        "run": {"runId": dag_run_id},
        "job": {"namespace": NAMESPACE, "name": dag_id},
        "root": {
            "run": {"runId": dag_run_id},
            "job": {"namespace": NAMESPACE, "name": dag_id},
        },
    }


def _make_event(
    event_type: str,
    event_time: str,
    run_uuid: str,
    job_name: str,
    job_type: str,
    inputs: list[dict],
    outputs: list[dict],
    parent: dict | None = None,
) -> dict:
    run_facets = {"parent": parent} if parent is not None else {}
    return {
        "eventType": event_type,
        "eventTime": event_time,
        "run": {"runId": run_uuid, "facets": run_facets},
        "job": {
            "namespace": NAMESPACE,
            "name": job_name,
            "facets": {"jobType": _job_type_facet(job_type)},
        },
        "inputs": inputs,
        "outputs": outputs,
        "producer": PRODUCER,
        "schemaURL": _RUN_EVENT_SCHEMA,
    }


def dag_run_events(dag_id: str, logical_date: str, tasks: list, failed_task: str | None = None) -> list:
    """Nhận dag_id, logical_date UTC dạng "...Z", danh sách task theo thứ tự chạy
    [{"task_id", "inputs": [tên dataset], "outputs": [tên dataset]}] và task lỗi (nếu có).
    Trả danh sách RunEvent 2-0-2 theo thứ tự thời gian:
    DAG START, rồi mỗi task START và COMPLETE (task lỗi phát FAIL, các task sau không chạy),
    cuối cùng DAG COMPLETE hoặc FAIL.

    Quy ước:
    - batch = "{dag_id}/{logical_date}"; runId = run_id(batch, tên job).
    - eventTime = logical_date + i giây, i là chỉ số sự kiện trong danh sách (0, 1, 2, ...).
    - job.facets.jobType: processingType "BATCH", integration "AIRFLOW", jobType "DAG" hoặc "TASK".
    - Sự kiện task có run.facets.parent: run.runId và job của DAG, root cũng trỏ về DAG run.
    - Dataset dùng namespace NAMESPACE, facets rỗng. Sự kiện DAG không có inputs/outputs.
    Mọi facet có _producer = PRODUCER và _schemaURL đúng phiên bản. validate_full phải qua.

    Khi bị kẹt, xem docs/STRETCH.md mục S11 và tài liệu Airflow OpenLineage "Job hierarchy".
    """
    start_dt = parse_utc(logical_date)
    batch = f"{dag_id}/{logical_date}"
    dag_run_id = run_id(batch, dag_id)
    parent = _parent_facet(dag_id, dag_run_id)

    events: list[dict] = []

    def next_time() -> str:
        return _fmt_utc(start_dt + timedelta(seconds=len(events)))

    events.append(_make_event("START", next_time(), dag_run_id, dag_id, "DAG", [], []))

    dag_failed = False
    for task in tasks:
        task_id = task["task_id"]
        task_job = f"{dag_id}.{task_id}"
        task_run_id = run_id(batch, task_job)
        task_inputs = [_dataset(name) for name in task.get("inputs") or []]
        task_outputs = [_dataset(name) for name in task.get("outputs") or []]

        events.append(
            _make_event("START", next_time(), task_run_id, task_job, "TASK", task_inputs, [], parent)
        )
        if failed_task is not None and task_id == failed_task:
            events.append(
                _make_event("FAIL", next_time(), task_run_id, task_job, "TASK", task_inputs, [], parent)
            )
            dag_failed = True
            break
        events.append(
            _make_event("COMPLETE", next_time(), task_run_id, task_job, "TASK", task_inputs, task_outputs, parent)
        )

    dag_terminal = "FAIL" if dag_failed else "COMPLETE"
    events.append(_make_event(dag_terminal, next_time(), dag_run_id, dag_id, "DAG", [], []))
    return events


def derive_task_graph(events: list) -> list:
    """Nhận danh sách sự kiện do dag_run_events tạo.
    Chỉ xét sự kiện COMPLETE của task (có facet parent). Một cạnh nối task A → task B khi một output
    của A là input của B và cả hai cùng DAG run. Trả [{"upstream", "downstream", "dataset"}]
    với upstream/downstream là tên job, sắp theo (upstream, downstream, dataset).
    """
    by_parent: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        if event.get("eventType") != "COMPLETE":
            continue
        parent = (event.get("run", {}).get("facets") or {}).get("parent")
        if not parent:
            continue
        parent_run_id = parent["run"]["runId"]
        by_parent[parent_run_id].append(event)

    edges: set[tuple[str, str, str]] = set()
    for task_events in by_parent.values():
        for upstream_ev in task_events:
            up_job = upstream_ev["job"]["name"]
            up_outputs = {ds["name"] for ds in upstream_ev.get("outputs") or []}
            if not up_outputs:
                continue
            for downstream_ev in task_events:
                down_job = downstream_ev["job"]["name"]
                if up_job == down_job:
                    continue
                down_inputs = {ds["name"] for ds in downstream_ev.get("inputs") or []}
                for ds_name in up_outputs & down_inputs:
                    edges.add((up_job, down_job, ds_name))

    return [
        {"upstream": up, "downstream": down, "dataset": ds}
        for up, down, ds in sorted(edges)
    ]