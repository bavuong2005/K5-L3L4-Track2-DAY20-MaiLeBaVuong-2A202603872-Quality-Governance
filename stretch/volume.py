from datetime import datetime
from fractions import Fraction
import math
import statistics


def _check_non_negative_int(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} phải là số nguyên không âm")


def _check_non_negative_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} phải là số không âm hữu hạn")
    return float(value)


def _check_positive_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} phải là số dương hữu hạn")
    return float(value)


def _parse_aware_iso(value: object, name: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{name} phải là chuỗi ISO-8601")
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{name} thiếu múi giờ")
    return dt


def volume_check(baseline: int, observed: int, minimum: float = 0.75) -> dict:
    """Nhận số hàng nền, số quan sát cùng cửa sổ và ngưỡng tối thiểu.
    Trả {"volume_ratio": float hoặc None, "action": "WARN" hoặc "PASS"}.
    Mẫu số 0 cho tỷ lệ None. Báo lỗi với số hàng âm hoặc ngưỡng ngoài đoạn từ 0 đến 1.
    260/1.000 = 0,26, thấp hơn 0,75 nên WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    _check_non_negative_int(baseline, "baseline")
    _check_non_negative_int(observed, "observed")
    if isinstance(minimum, bool) or not isinstance(minimum, (int, float)) or not math.isfinite(minimum) or not (0 <= minimum <= 1):
        raise ValueError("minimum phải nằm trong đoạn [0, 1]")

    if baseline == 0:
        return {"volume_ratio": None, "action": "WARN"}

    ratio = observed / baseline
    return {
        "volume_ratio": ratio,
        "action": "WARN" if ratio < minimum else "PASS",
    }


def freshness_check(checked_at: str, latest_published_at: str, max_minutes: float = 15) -> dict:
    """Nhận thời điểm kiểm và mốc công bố mới nhất dạng ISO-8601 có múi giờ (chấp nhận hậu tố Z).
    Trả {"age_minutes": float, "action": "WARN" hoặc "PASS"}.
    WARN khi tuổi dữ liệu lớn hơn ngưỡng; đúng bằng ngưỡng vẫn PASS.
    Báo lỗi khi thiếu múi giờ, khi mốc công bố nằm sau thời điểm kiểm, hoặc ngưỡng không dương hay không hữu hạn.
    Kiểm 08:20, mốc mới nhất 08:01 cho 19 phút, lớn hơn 15 nên WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    _check_positive_number(max_minutes, "max_minutes")
    checked_dt = _parse_aware_iso(checked_at, "checked_at")
    latest_dt = _parse_aware_iso(latest_published_at, "latest_published_at")

    age_seconds = (checked_dt - latest_dt).total_seconds()
    if age_seconds < 0:
        raise ValueError("latest_published_at không được nằm sau checked_at")

    age_minutes = age_seconds / 60.0
    return {
        "age_minutes": age_minutes,
        "action": "WARN" if age_minutes > max_minutes else "PASS",
    }


def baseline_band(history: list, observed, sensitivity: float = 3, direction: str = "drop") -> dict:
    """Nhận lịch sử cùng khung giờ, giá trị quan sát, hệ số nhạy và hướng theo dõi.
    Kỳ vọng là trung bình lịch sử, độ lệch chuẩn mẫu (n−1), dải là kỳ vọng ± sensitivity·std.
    Trả {"expected", "lower", "upper", "z_score", "action"} với các số làm tròn 2 chữ số.
    direction nhận "drop", "spike" hoặc "both"; WARN khi quan sát ra ngoài dải về phía theo dõi.
    Độ lệch chuẩn 0 cho z_score None và vẫn WARN nếu quan sát khác kỳ vọng theo hướng theo dõi.
    Báo lỗi khi lịch sử dưới 2 điểm, có giá trị âm, không phải số hoặc không hữu hạn (NaN, vô cực),
    sensitivity ≤ 0 hoặc không hữu hạn, direction lạ.
    Lịch sử 940, 984, 1.020 cho dải 861,13–1.101,53; hôm nay 260 nên z ≈ −18,0 và WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    if not isinstance(history, list) or len(history) < 2:
        raise ValueError("history phải là danh sách có ít nhất 2 điểm")
    clean_history = [_check_non_negative_number(v, "history") for v in history]
    obs = _check_non_negative_number(observed, "observed")
    sens = _check_positive_number(sensitivity, "sensitivity")
    if direction not in ("drop", "spike", "both"):
        raise ValueError("direction phải thuộc drop, spike hoặc both")

    mean = statistics.mean(clean_history)
    std = statistics.stdev(clean_history)
    lower = mean - sens * std
    upper = mean + sens * std

    if direction == "drop":
        warn = obs < lower
    elif direction == "spike":
        warn = obs > upper
    else:
        warn = obs < lower or obs > upper

    z_score = None if std == 0 else round((obs - mean) / std, 2)
    return {
        "expected": round(mean, 2),
        "lower": round(lower, 2),
        "upper": round(upper, 2),
        "z_score": z_score,
        "action": "WARN" if warn else "PASS",
    }


def _batch_share(batch: object, value: str) -> float:
    if not isinstance(batch, dict):
        raise ValueError("Mỗi lô phải là dict đếm theo trạng thái")
    total = 0.0
    for count in batch.values():
        total += _check_non_negative_number(count, "count")
    if total == 0:
        raise ValueError("Tổng số hàng của lô phải lớn hơn 0")
    target_count = _check_non_negative_number(batch.get(value, 0), "count")
    return target_count / total


def distribution_check(history: list, observed: dict, value: str = "paid", sensitivity: float = 3) -> dict:
    """Nhận lịch sử số hàng theo trạng thái của từng lô (kết quả GROUP BY status) và lô quan sát.
    Tính tỷ trọng của trạng thái value trong mỗi lô rồi so bằng baseline_band(direction="both").
    Trả {"share", "expected", "lower", "upper", "z_score", "action"}.
    Báo lỗi khi một lô có tổng 0, khi số hàng âm hoặc không phải số.
    Ba lô trước có paid 22 %, 23 %, 21 %; lô thứ tư còn 4 % nên WARN.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    if not isinstance(history, list):
        raise ValueError("history phải là danh sách các lô")
    history_shares = [_batch_share(batch, value) for batch in history]
    obs_share = _batch_share(observed, value)
    band = baseline_band(history_shares, obs_share, sensitivity=sensitivity, direction="both")
    return {"share": obs_share, **band}


def slo_check(good: int, total: int, target: float = 0.99) -> dict:
    """Nhận số lượt tốt, tổng số lượt và mục tiêu SLO trong khoảng (0, 1).
    Trả {"sli": float hoặc None, "budget_remaining": float hoặc None, "action": "PASS" hoặc "WARN"}.
    budget_remaining = 1 − bad/((1 − target)·total), có thể âm. Tổng 0 cho None và PASS.
    So tại đúng biên bằng Fraction. Báo lỗi khi good > total, khi số âm, khi target ngoài (0, 1).
    199/200 = 0,995 ≥ 0,99 nên PASS với budget_remaining 0,5.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58.
    """
    _check_non_negative_int(good, "good")
    _check_non_negative_int(total, "total")
    if good > total:
        raise ValueError("good không được lớn hơn total")
    if isinstance(target, bool) or not isinstance(target, (int, float)) or not math.isfinite(target) or not (0 < target < 1):
        raise ValueError("target phải nằm trong khoảng (0, 1)")

    if total == 0:
        return {"sli": None, "budget_remaining": None, "action": "PASS"}

    target_frac = Fraction(str(target))
    sli_frac = Fraction(good, total)
    bad = total - good
    budget_frac = 1 - Fraction(bad, total) / (1 - target_frac)

    return {
        "sli": float(sli_frac),
        "budget_remaining": float(budget_frac),
        "action": "PASS" if sli_frac >= target_frac else "WARN",
    }