from bref.analyze.spill import SpillableRecords


def test_spillable_records_preserves_order_and_sequence_access():
    records = SpillableRecords(threshold=2)
    for value in ("first", "second", "third"):
        records.append(value)

    result = records.finish()

    assert len(result) == 3
    assert result[1] == "second"
    assert tuple(result) == ("first", "second", "third")
    result.close()


def test_small_record_sets_stay_in_memory():
    records = SpillableRecords(threshold=2)
    records.extend(("first", "second"))

    result = records.finish()

    assert result == ("first", "second")
