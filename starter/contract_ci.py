from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership

_CLASSIFICATION_RANK = {"public": 0, "internal": 1, "restricted": 2}


def _enum_classification(old_enum: object, new_enum: object) -> str:
    if old_enum is None:
        return "BREAKING"
    if new_enum is None:
        return "COMPATIBLE"
    return "COMPATIBLE" if set(old_enum).issubset(set(new_enum)) else "BREAKING"


def _classification_change(old_cls: object, new_cls: object) -> str:
    old_rank = _CLASSIFICATION_RANK.get(str(old_cls), 0)
    new_rank = _CLASSIFICATION_RANK.get(str(new_cls), 0)
    return "BREAKING" if new_rank > old_rank else "COMPATIBLE"


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes: list[Change] = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))

    for field in sorted(old.keys() & new.keys()):
        old_col, new_col = old[field], new[field]

        old_type, new_type = logical_type(old_col), logical_type(new_col)
        if old_type != new_type:
            type_cls = "COMPATIBLE" if old_type in ("integer", "int") and new_type == "bigint" else "BREAKING"
            changes.append(Change(field, "TYPE", type_cls, old_type, new_type))

        old_req, new_req = bool(old_col.get("required")), bool(new_col.get("required"))
        if old_req != new_req:
            req_cls = "BREAKING" if new_req else "COMPATIBLE"
            changes.append(Change(field, "REQUIRED", req_cls, old_req, new_req))

        old_enum, new_enum = enum(old_col), enum(new_col)
        if old_enum != new_enum:
            changes.append(Change(field, "ENUM", _enum_classification(old_enum, new_enum), old_enum, new_enum))

        old_cls, new_cls = old_col.get("classification"), new_col.get("classification")
        if old_cls != new_cls:
            changes.append(Change(field, "CLASSIFICATION", _classification_change(old_cls, new_cls), old_cls, new_cls))

        old_desc, new_desc = old_col.get("description"), new_col.get("description")
        if old_desc != new_desc:
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", old_desc, new_desc))

    old_pk, new_pk = contract_primary_key(base), contract_primary_key(proposed)
    if old_pk != new_pk:
        changes.append(Change("primaryKey", "PRIMARY_KEY", "BREAKING", old_pk, new_pk))

    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if not changes:
        return "patch"
    if any(change.classification == "BREAKING" for change in changes):
        return "major"
    if any(change.kind != "DESCRIPTION" for change in changes):
        return "minor"
    return "patch"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")

    changes = classify_changes(base, proposed)
    old_ver = version(base)
    new_ver = version(proposed)
    bump = required_bump(changes)
    major_bump = new_ver[0] > old_ver[0]

    if bump == "major" and not major_bump:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)

    if bump == "minor":
        bump_ok = major_bump or (new_ver[0] == old_ver[0] and new_ver[1] > old_ver[1])
    else:
        bump_ok = new_ver > old_ver

    if not bump_ok:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)

    if major_bump:
        approved_consumers = {
            approval.consumer_id
            for approval in trusted_approvals
            if approval.to_version == proposed.document["version"]
            and approval.candidate_sha256 == proposed.sha256
        }
        if not ownership.required_consumers.issubset(approved_consumers):
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)

        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)

    if not rows or not fixture_valid(proposed, rows, migration if major_bump else None):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)

    reason = "MIGRATION_VERIFIED" if major_bump else "COMPATIBLE_CHANGE"
    return CiResult("PASS", reason, "PASS", changes)