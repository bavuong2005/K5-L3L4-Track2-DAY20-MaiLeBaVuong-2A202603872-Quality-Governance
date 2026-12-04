import argparse
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.contracts import load_contract
from lib.io import canonical, read_jsonl, write_json, write_text
from lib.llm import draft
from lib.paths import CONTRACTS, DATA, RESULTS
from stretch.draft_review import review


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    match = re.match(r"^```(?:ya?ml)?\s*\n(.*?)\n```$", stripped, flags=re.S | re.I)
    return match.group(1).strip() if match else stripped


def _sample_receipts(limit: int = 50) -> list[dict]:
    rows = read_jsonl(DATA / "integration/order_events.jsonl")[:limit]
    filtered: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        after = row.get("after") if isinstance(row.get("after"), dict) else {}
        source = row.get("source") if isinstance(row.get("source"), dict) else {}
        filtered.append({
            "order_id": after.get("order_id"),
            "customer_id": after.get("customer_id"),
            "status": after.get("status"),
            "amount_vnd": after.get("amount_vnd"),
            "currency": after.get("currency"),
            "event_at": after.get("event_at"),
            "source_seq": source.get("source_seq"),
        })
    return filtered


def run(out):
    """Nhận thư mục results cần ghi bản nháp, đối chiếu và usage.
    Trả danh sách vấn đề từ bản nháp so với hợp đồng chuẩn.
    Xử lý YAML sai hoặc YAML bọc trong code fence. Mặc định mock.
    Mẫu tối đa 50 lần nhận cho bản nháp mock có 4 sai lệch.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và B-M1 s97.
    """
    out_dir = Path(out)
    stretch_dir = out_dir / "stretch"
    stretch_dir.mkdir(parents=True, exist_ok=True)

    samples = _sample_receipts(50)
    raw_draft = draft(canonical(samples), out_dir)
    cleaned_yaml = _strip_code_fence(raw_draft)
    write_text(stretch_dir / "draft_orders.odcs.yaml", cleaned_yaml + "\n")

    orders = load_contract(CONTRACTS / "orders.odcs.yaml")
    customers = load_contract(CONTRACTS / "customers.odcs.yaml")

    try:
        document = yaml.safe_load(cleaned_yaml)
        if not isinstance(document, dict) or not isinstance(document.get("schema"), list):
            issues = ["INVALID_DRAFT"]
        else:
            issues = review(document, orders, customers)
    except Exception:
        issues = ["INVALID_DRAFT"]

    write_json(stretch_dir / "draft_review.json", {"issues": issues})
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="So bản nháp ODCS với hợp đồng chuẩn")
    parser.add_argument("--out", type=Path, default=RESULTS)
    print("\n".join(run(parser.parse_args().out)))