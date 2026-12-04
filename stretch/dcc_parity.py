import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import duckdb
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.harness import ci_matrix
from lib.io import read_jsonl, read_yaml, write_json
from lib.paths import CONTRACTS, FIXTURES, RESULTS, ROOT, SCHEMAS


def _find_dcc() -> list[str]:
    override = os.environ.get("LAB_DCC_BIN")
    if override:
        return [override]
    binary = shutil.which("datacontract")
    if binary:
        return [binary]
    raise RuntimeError("Thiếu CLI datacontract. Cài hoặc chạy bằng datacontract-cli==1.2.12.")


def _prepare_duckdb(db_path: Path, rows_path: Path) -> None:
    rows = read_jsonl(rows_path)
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE orders (order_id VARCHAR, customer_id VARCHAR, order_status VARCHAR, "
            "amount_vnd BIGINT, currency VARCHAR, event_at VARCHAR, source_seq BIGINT)"
        )
        for r in rows:
            con.execute(
                "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    r.get("order_id"),
                    r.get("customer_id"),
                    r.get("order_status", r.get("status")),
                    r.get("amount_vnd"),
                    r.get("currency"),
                    r.get("event_at"),
                    r.get("source_seq"),
                ],
            )
    finally:
        con.close()


def run(out):
    """Nhận thư mục đích cho JUnit và JSON parity.
    Trả danh sách kết quả DCC và core theo ca, đồng thời ghi out/dcc_parity.json dạng
    {"cases": [{"case", "core", "breaking_exit", "ci_exit", ...}], "explanation": "..."}.
    Báo lỗi rõ nếu thiếu CLI. Ghi kết quả CLI kể cả khi phát hiện breaking.
    Ghi 3 ca đối chiếu cho 1 minor và 2 major.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s38–s44.
    """
    dcc = _find_dcc()
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)

    base_path = CONTRACTS / "orders.odcs.yaml"
    fixture_dir = FIXTURES / "cp3"
    case_specs = [
        ("minor_rename", fixture_dir / "minor_rename.odcs.yaml"),
        ("major_unapproved", fixture_dir / "major.odcs.yaml"),
        ("major_approved", fixture_dir / "major.odcs.yaml"),
    ]

    cases: list[dict] = []
    with TemporaryDirectory(dir=ROOT / ".work" if (ROOT / ".work").is_dir() else None) as tmp:
        tmp_dir = Path(tmp)
        core_results = ci_matrix(tmp_dir / "core_ci")
        db_path = tmp_dir / "orders.duckdb"
        _prepare_duckdb(db_path, fixture_dir / "orders_v2.jsonl")

        for case_name, proposed_path in case_specs:
            doc = read_yaml(proposed_path)
            doc["servers"] = [{"server": "lab", "type": "duckdb", "path": str(db_path)}]
            candidate_copy = tmp_dir / f"{case_name}.odcs.yaml"
            candidate_copy.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

            breaking = subprocess.run(
                [*dcc, "breaking", str(base_path), str(candidate_copy)],
                capture_output=True,
                text=True,
            )
            junit_path = out_dir / f"dcc_{case_name}.xml"
            ci_proc = subprocess.run(
                [
                    *dcc, "ci", str(candidate_copy),
                    "--server", "lab",
                    "--output-format", "junit",
                    "--output", str(junit_path),
                ],
                capture_output=True,
                text=True,
            )
            core = core_results[case_name]
            cases.append({
                "case": case_name,
                "core": {"decision": core.decision, "reason": core.reason},
                "breaking_exit": breaking.returncode,
                "ci_exit": ci_proc.returncode,
                "junit": str(junit_path),
            })

    explanation = (
        "datacontract-cli kiểm tra phá vỡ cấu trúc (breaking) và tính hợp lệ schema/dữ liệu trên server, "
        "nhưng không kiểm tra quy tắc tăng version semver, phê duyệt consumer gắn SHA-256 từ registry base "
        "hay migration — nên kết quả có thể khác cổng phê duyệt core."
    )
    write_json(out_dir / "dcc_parity.json", {"cases": cases, "explanation": explanation})
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy so chéo datacontract-cli")
    parser.add_argument("--out", type=Path, default=RESULTS / "stretch")
    run(parser.parse_args().out)