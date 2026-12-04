from collections import defaultdict

from lib.clock import parse_utc


def check_training(rows):
    """Nhận các hàng kèm order_id, feature_id, split và hai mốc UTC.
    Trả {"decision": "HOLD" hoặc "PASS", "future_features": [feature_id, đã sắp xếp],
    "overlap_orders": [order_id, đã sắp xếp]}.
    Feature đúng mốc dự báo được chấp nhận. Một đơn có thể có nhiều hàng trong cùng split.
    Một đơn xuất hiện ở 2 split dẫn đến HOLD.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch8 s83–s92.
    """
    future_features: set[str] = set()
    order_splits: dict[str, set[str]] = defaultdict(set)

    for row in rows:
        order_id = row["order_id"]
        feature_id = row["feature_id"]
        split = row["split"]
        prediction_at = parse_utc(row["prediction_at"])
        available_at = parse_utc(row["available_at"])

        if available_at > prediction_at:
            future_features.add(feature_id)
        order_splits[order_id].add(split)

    overlap_orders = sorted(
        order_id for order_id, splits in order_splits.items() if len(splits) > 1
    )
    sorted_future = sorted(future_features)
    decision = "HOLD" if (sorted_future or overlap_orders) else "PASS"

    return {
        "decision": decision,
        "future_features": sorted_future,
        "overlap_orders": overlap_orders,
    }