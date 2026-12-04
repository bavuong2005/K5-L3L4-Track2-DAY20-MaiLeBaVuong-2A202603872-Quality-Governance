from lib.contracts import contract_columns, contract_primary_key, enum
from lib.types import Contract


def review(document: dict, orders: Contract, customers: Contract) -> list[str]:
    """Nhận document ODCS dự thảo (dict đọc từ YAML) và hai đối tượng Contract chuẩn
    (lib.contracts.load_contract), không phải dict.
    Trả danh sách mã sai lệch, mỗi mã tối đa một lần: PHONE_CLASSIFICATION (nhãn phone khác
    customers), AMOUNT_REQUIRED (required của amount_vnd khác orders), STATUS_ENUM (miền status
    khác orders), PRIMARY_KEY (khóa chính khác orders). Bản nháp không đọc được thành hợp đồng
    được ghi nhận ở run() bằng mã INVALID_DRAFT.
    So cả thuộc tính thiếu và miền enum thiếu giá trị.
    Bản nháp mock có 4 sai lệch, trong đó enum status thiếu 1 giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và B-M1 s97.
    """
    draft_contract = Contract(document=document, sha256="")
    draft_cols = contract_columns(draft_contract)
    order_cols = contract_columns(orders)
    customer_cols = contract_columns(customers)

    issues: list[str] = []

    draft_phone = draft_cols.get("phone")
    expected_phone_cls = customer_cols["phone"].get("classification")
    if draft_phone is None or draft_phone.get("classification") != expected_phone_cls:
        issues.append("PHONE_CLASSIFICATION")

    draft_amount = draft_cols.get("amount_vnd")
    expected_amount_req = bool(order_cols["amount_vnd"].get("required"))
    if draft_amount is None or bool(draft_amount.get("required")) != expected_amount_req:
        issues.append("AMOUNT_REQUIRED")

    draft_status = draft_cols.get("status")
    expected_status_enum = enum(order_cols["status"])
    if draft_status is None or enum(draft_status) != expected_status_enum:
        issues.append("STATUS_ENUM")

    if contract_primary_key(draft_contract) != contract_primary_key(orders):
        issues.append("PRIMARY_KEY")

    return issues