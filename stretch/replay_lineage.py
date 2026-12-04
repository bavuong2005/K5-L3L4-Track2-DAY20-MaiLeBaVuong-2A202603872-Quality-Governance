import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.io import canonical, read_jsonl, write_json
from lib.paths import RESULTS
from lib.runevent import NAMESPACE, validate


def replay(events, url, out):
    """Nhận đường dẫn JSONL, địa chỉ API và tệp JSON kết quả.
    Trả danh sách mã HTTP đã nhận (theo thứ tự event) và ghi kèm danh sách job vào tệp out.
    Xác thực schema mỗi event trước khi gửi. Phân biệt lỗi HTTP với mã 200 hoặc 201.
    Ca full gửi 8 event. Run A nhận 8 mã HTTP 201.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s75–s82.
    """
    records = read_jsonl(Path(events))
    statuses: list[int] = []

    for event in records:
        validate(event)
        req = Request(
            url,
            data=canonical(event).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=10) as resp:
            status = resp.status
        if status not in (200, 201):
            raise RuntimeError(f"Marquez trả mã HTTP không hợp lệ: {status}")
        statuses.append(status)

    parsed = urlsplit(url)
    jobs_url = f"{parsed.scheme}://{parsed.netloc}/api/v1/namespaces/{quote(NAMESPACE, safe='')}/jobs"
    with urlopen(Request(jobs_url, method="GET"), timeout=10) as resp:
        jobs_payload = json.loads(resp.read().decode("utf-8"))

    write_json(Path(out), {"statuses": statuses, "jobs": jobs_payload.get("jobs", [])})
    return statuses


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Phát lại RunEvent vào Marquez")
    parser.add_argument("--events", type=Path, default=RESULTS / "lineage/full/events.jsonl")
    port = int(os.environ.get("LAB_PORT_BASE", 29200)) + 1
    parser.add_argument("--url", default=f"http://127.0.0.1:{port}/api/v1/lineage")
    parser.add_argument("--out", type=Path, default=RESULTS / "stretch/marquez_jobs.json")
    args = parser.parse_args()
    replay(args.events, args.url, args.out)