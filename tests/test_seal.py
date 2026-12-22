import duckdb
import numpy as np
import pytest

from traceproof.data.seal import seal as seal_one
from traceproof.data.splits import assign_split, last_full_day, time_cutoffs


def seal(raw, public, sealed, results):
    return {name: seal_one(name, raw, public, sealed, results) for name in ("ibm", "vesta")}


HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)


def ibm_row(day, i, laundering=0):
    return (
        f"2022/09/{day:02d} {i // 60:02d}:{i % 60:02d},070,8000F{i:04d},0012,8001A{i:04d},"
        f"{i + 1}.50,US Dollar,{i + 1}.50,US Dollar,ACH,{laundering}"
    )


@pytest.fixture
def world(tmp_path):
    raw = tmp_path / "raw it's"  # a space and a quote, to test path handling
    raw.mkdir()
    n = 200
    (raw / "train_transaction.csv").write_text(
        "TransactionID,isFraud,TransactionDT,card1\n"
        + "".join(f"{i},{int(i % 10 == 0)},{1000 + i * 5},{i % 7}\n" for i in range(n))
    )
    (raw / "train_identity.csv").write_text(
        "TransactionID,DeviceInfo\n" + "".join(f"{i},d{i}\n" for i in range(0, n, 3))
    )
    # Ten normal days of 100 rows, then a tiny all-laundering tail.
    bad = {(2, 5), (2, 6), (6, 99), (7, 1), (10, 4), (10, 5)}
    rows = [ibm_row(d, i, int((d, i) in bad)) for d in range(1, 11) for i in range(100)]
    rows += [ibm_row(12, i, 1) for i in range(3)]
    (raw / "HI-Small_Trans.csv").write_text("\n".join([HEADER, *rows]) + "\n")
    groups = {
        "FAN-OUT:  Max 2-degree Fan-Out": [(2, 5), (2, 6)],
        "CYCLE:  Max 2 hops": [(6, 99), (7, 1)],
        "STACK": [(10, 4), (10, 5)],
    }
    text = ""
    for title, keys in groups.items():
        body = "\n".join(ibm_row(d, i, 1) for d, i in keys)
        name = title.split(":")[0]
        text += f"BEGIN LAUNDERING ATTEMPT - {title}\n{body}\nEND LAUNDERING ATTEMPT - {name}\n\n"
    (raw / "HI-Small_Patterns.txt").write_text(text)
    (raw / "download.zip").write_bytes(b"contains labels")
    return raw, tmp_path / "public", tmp_path / "sealed", tmp_path / "results"


def read(path, columns="*"):
    return duckdb.sql(f"SELECT {columns} FROM read_parquet('{path}')").fetchall()


def test_split_is_ordered_and_keeps_ties_together():
    t = np.repeat(np.arange(50), 4)
    split = assign_split(t, time_cutoffs(t))
    assert t[split == "train"].max() < t[split == "validation"].min()
    assert t[split == "validation"].max() < t[split == "test"].min()


def test_tail_rule_only_cuts_the_end():
    assert last_full_day([(1, 100), (2, 2), (3, 100), (4, 90), (5, 3), (6, 1)]) == 4


def test_no_public_test_file_has_labels(world):
    raw, public, sealed, _ = world
    seal(*world)
    for path in public.glob("*test*"):
        names = duckdb.sql(f"SELECT * FROM read_parquet('{path}')").columns
        assert not {"isFraud", "is_laundering"} & set(names)
    assert len(list(public.glob("*test*"))) == 2
    assert not any(raw.iterdir())
    assert (sealed / "ibm" / "raw" / "download.zip").exists()


def test_sealed_labels_line_up_with_test_rows(world):
    _, public, sealed, _ = world
    seal(*world)
    for test, labels, key in (
        ("vesta_test_unlabelled", "vesta_test_labels", "TransactionID"),
        ("ibm_test_unlabelled", "ibm_test_labels", "txn_id"),
    ):
        assert read(public / f"{test}.parquet", key) == read(
            sealed / labels.split("_")[0] / f"{labels}.parquet", key
        )
    assert all(
        y == int(i % 10 == 0) for i, y in read(sealed / "vesta" / "vesta_test_labels.parquet")
    )


def test_ibm_tail_accounts_and_patterns(world):
    _, public, sealed, _ = world
    result = seal(*world)
    assert result["ibm"]["tail_rows_cut"] == 3
    assert result["ibm"]["last_day_kept"] == "2022-09-10"
    # Bank codes keep leading zeros and are part of the account id.
    accounts = read(public / "ibm_train.parquet", "from_account")
    assert all(a.startswith("070_8000F") for (a,) in accounts)
    assert {r[0] for r in read(public / "ibm_patterns.parquet", "pattern_type")} == {"FAN-OUT"}
    hidden = {
        tuple(r)
        for r in read(sealed / "ibm" / "ibm_patterns_sealed.parquet", "pattern_type, assigned")
    }
    assert hidden == {("CYCLE", "crosses"), ("STACK", "test")}


def test_refuses_to_run_twice_or_on_missing_files(world, tmp_path):
    seal(*world)
    with pytest.raises(SystemExit, match="Already sealed"):
        seal(*world)
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="Nothing was changed"):
        seal(empty, tmp_path / "p2", tmp_path / "s2", tmp_path / "r2")
    assert not (tmp_path / "s2").exists()


def test_sealing_one_dataset_leaves_the_other_alone(world):
    raw, public, sealed, results = world
    seal_one("ibm", raw, public, sealed, results)
    assert {p.name for p in raw.iterdir()} == {"train_transaction.csv", "train_identity.csv"}
    assert not list(public.glob("vesta*"))
