"""S13: xuất kết quả chất lượng thành metric Prometheus (Track 5 / Module 6: Prometheus + Grafana).

Job batch không sống đủ lâu để Prometheus scrape, nên mẫu chuẩn là đẩy lên Pushgateway
rồi Prometheus scrape Pushgateway với honor_labels: true. Bài này viết định dạng text exposition
bằng tay để hiểu nó; khi làm thật có thể dùng prometheus-client (CollectorRegistry + push_to_gateway).
"""

from urllib.parse import urlparse
from urllib.request import Request, urlopen

from lib.clock import parse_utc

ACTION_LEVEL = {"PASS": 0, "WARN": 1, "QUARANTINE": 2, "HOLD": 3}


def _escape_label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_labels(labels: dict[str, str]) -> str:
    parts = [f'{key}="{_escape_label(labels[key])}"' for key in sorted(labels)]
    return "{" + ",".join(parts) + "}"


def render_metrics(rules: list, batch_action: str, finished_at: str) -> str:
    """Nhận kết quả luật [{"rule_id", "dimension", "pass_rate" (0–100 hoặc None), "eligible_count"}],
    hành động của batch (PASS/WARN/QUARANTINE/HOLD) và mốc kết thúc UTC "...Z".
    Trả văn bản text exposition 0.0.4, mỗi họ metric có dòng # HELP và # TYPE gauge:
    - n20_quality_rule_pass_ratio{dimension,rule_id}: pass_rate / 100, làm tròn 4 chữ số.
      Luật có pass_rate None (không có hàng đủ điều kiện) thì bỏ qua, không phát NaN.
    - n20_quality_rule_eligible_rows{dimension,rule_id}: eligible_count (mọi luật).
    - n20_quality_batch_action_level: theo ACTION_LEVEL.
    - n20_quality_last_success_timestamp_seconds: epoch giây của finished_at, chỉ khi batch PASS hoặc WARN.
    Nhãn sắp theo tên; giá trị nhãn thoát \\ thành \\\\, " thành \\" và xuống dòng thành \\n.
    Mẫu trong cùng họ sắp theo rule_id. Văn bản kết thúc bằng một ký tự xuống dòng.
    """
    if batch_action not in ACTION_LEVEL:
        raise ValueError(f"batch_action không hợp lệ: {batch_action}")

    sorted_rules = sorted(rules, key=lambda r: r["rule_id"])
    lines: list[str] = [
        "# HELP n20_quality_rule_pass_ratio Rule pass ratio between 0 and 1.",
        "# TYPE n20_quality_rule_pass_ratio gauge",
    ]
    for rule in sorted_rules:
        pass_rate = rule.get("pass_rate")
        if pass_rate is None:
            continue
        labels = _format_labels({"dimension": rule["dimension"], "rule_id": rule["rule_id"]})
        ratio = round(pass_rate / 100, 4)
        lines.append(f"n20_quality_rule_pass_ratio{labels} {ratio}")

    lines.extend([
        "# HELP n20_quality_rule_eligible_rows Number of eligible rows evaluated by the rule.",
        "# TYPE n20_quality_rule_eligible_rows gauge",
    ])
    for rule in sorted_rules:
        labels = _format_labels({"dimension": rule["dimension"], "rule_id": rule["rule_id"]})
        lines.append(f"n20_quality_rule_eligible_rows{labels} {rule['eligible_count']}")

    lines.extend([
        "# HELP n20_quality_batch_action_level Batch quality action severity level.",
        "# TYPE n20_quality_batch_action_level gauge",
        f"n20_quality_batch_action_level {ACTION_LEVEL[batch_action]}",
    ])

    if batch_action in ("PASS", "WARN"):
        epoch = parse_utc(finished_at).timestamp()
        epoch_val = int(epoch) if epoch.is_integer() else epoch
        lines.extend([
            "# HELP n20_quality_last_success_timestamp_seconds Unix timestamp of last successful batch.",
            "# TYPE n20_quality_last_success_timestamp_seconds gauge",
            f"n20_quality_last_success_timestamp_seconds {epoch_val}",
        ])

    return "\n".join(lines) + "\n"


def push_metrics(text: str, gateway_url: str, job: str = "n20_quality") -> int:
    """Tùy chọn, cần Pushgateway (compose profile obs). Gửi PUT {gateway_url}/metrics/job/{job}
    với Content-Type "text/plain; version=0.0.4". Trả mã HTTP. Chỉ chạy với địa chỉ 127.0.0.1.
    """
    parsed = urlparse(gateway_url)
    if parsed.scheme not in ("http", "https") or parsed.hostname != "127.0.0.1":
        raise ValueError("Chỉ cho phép đẩy metric tới địa chỉ 127.0.0.1")

    url = f"{gateway_url.rstrip('/')}/metrics/job/{job}"
    req = Request(
        url,
        data=text.encode("utf-8"),
        method="PUT",
        headers={"Content-Type": "text/plain; version=0.0.4"},
    )
    with urlopen(req, timeout=10) as response:
        return response.status