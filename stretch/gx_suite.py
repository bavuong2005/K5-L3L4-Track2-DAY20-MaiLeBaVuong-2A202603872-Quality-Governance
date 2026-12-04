from lib.db import STATUSES


def check(rows):
    """Nhận các hàng mẫu trong phạm vi Q03–Q05.
    Trả success boolean của GX Checkpoint.
    Xét cả số tiền sai kiểu và khóa ghép.
    Hai hàng trùng một khóa tạo 1 nhóm lỗi.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch3 s20–s31.
    """
    import great_expectations as gx
    import pandas as pd

    df = pd.DataFrame(rows)
    if df.empty:
        return True

    context = gx.get_context(mode="ephemeral")
    datasource = context.data_sources.add_pandas("orders_pandas")
    asset = datasource.add_dataframe_asset("orders_scope")
    batch_def = asset.add_batch_definition_whole_dataframe("orders_batch")

    suite = context.suites.add(gx.ExpectationSuite(name="orders_q03_q05"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="customer_id"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToMatchRegex(column="customer_id", regex=r"\S"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(column="amount_is_integer", value_set=[True]))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="amount_vnd"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeBetween(column="amount_vnd", min_value=0))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="status"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(column="status", value_set=list(STATUSES)))
    suite.add_expectation(
        gx.expectations.ExpectCompoundColumnsToBeUnique(column_list=["order_id", "source_seq"])
    )

    validation_def = context.validation_definitions.add(
        gx.ValidationDefinition(name="orders_validation", data=batch_def, suite=suite)
    )
    checkpoint = context.checkpoints.add(
        gx.Checkpoint(name="orders_checkpoint", validation_definitions=[validation_def])
    )
    result = checkpoint.run(batch_parameters={"dataframe": df})
    return bool(result.success)