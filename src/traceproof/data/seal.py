"""Split a dataset by time and move every test answer outside the repo.

A human runs this once per dataset, in their own terminal:  make seal-ibm, make seal-vesta

Writes train/validation data and *unlabelled* test data to data/public. Moves test labels,
pattern answers and all raw files to ~/traceproof-sealed. Prints nothing about test labels.
This is a procedural safeguard on one computer, not proof against cheating.
"""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

import duckdb

from traceproof.data.splits import last_full_day, time_cutoffs

VESTA_FILES = ("train_transaction.csv", "train_identity.csv")
IBM_FILES = ("HI-Small_Trans.csv", "HI-Small_Patterns.txt")
# The IBM header repeats "Account", so columns are named by position.
IBM_COLUMNS = (
    "ts", "from_bank", "from_acct", "to_bank", "to_acct", "amount_received",
    "receiving_currency", "amount_paid", "payment_currency", "payment_format", "is_laundering",
)  # fmt: skip
IBM_SCHEMA = "{" + ", ".join(f"'{c}': 'VARCHAR'" for c in IBM_COLUMNS) + "}"
BEGIN = re.compile(r"BEGIN LAUNDERING ATTEMPT\s*-\s*([^:]+)")


def _q(path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _copy(con, query: str, path: Path) -> int:
    con.execute(f"COPY ({query}) TO {_q(path)} (FORMAT parquet, COMPRESSION zstd)")
    return con.execute(f"SELECT count(*) FROM read_parquet({_q(path)})").fetchone()[0]


def seal_vesta(con, raw: Path, public: Path, sealed: Path) -> dict:
    tx, identity = (raw / f for f in VESTA_FILES)
    con.execute(
        f"""CREATE OR REPLACE TABLE vesta AS
        SELECT * FROM read_csv({_q(tx)}, sample_size=-1) AS tx
        LEFT JOIN read_csv({_q(identity)}, sample_size=-1) AS idn USING (TransactionID)"""
    )
    cut = time_cutoffs(con.execute("SELECT TransactionDT FROM vesta").fetchnumpy()["TransactionDT"])
    a, b = int(cut.validation_start), int(cut.test_start)
    order = "ORDER BY TransactionDT, TransactionID"
    rows = {
        "train": _copy(
            con,
            f"SELECT * FROM vesta WHERE TransactionDT < {a} {order}",
            public / "vesta_train.parquet",
        ),
        "validation": _copy(
            con,
            f"SELECT * FROM vesta WHERE TransactionDT >= {a} AND TransactionDT < {b} {order}",
            public / "vesta_validation.parquet",
        ),
        "test": _copy(
            con,
            f"SELECT * EXCLUDE (isFraud) FROM vesta WHERE TransactionDT >= {b} {order}",
            public / "vesta_test_unlabelled.parquet",
        ),
    }
    labels = _copy(
        con,
        f"SELECT TransactionID, isFraud FROM vesta WHERE TransactionDT >= {b} {order}",
        sealed / "vesta_test_labels.parquet",
    )
    total = con.execute("SELECT count(*) FROM vesta").fetchone()[0]
    if sum(rows.values()) != total or labels != rows["test"]:
        raise RuntimeError("Vesta row counts do not add up")
    return {"rows": rows, "validation_start": a, "test_start": b}


def parse_patterns(path: Path) -> list[tuple]:
    """Return (pattern_id, pattern_type, *row) for every transaction in the pattern file."""
    out, kind, pattern_id = [], None, 0
    for line in path.read_text().splitlines():
        line = line.strip()
        if begin := BEGIN.match(line):
            kind, pattern_id = begin.group(1).strip(), pattern_id + 1
        elif line.startswith("END LAUNDERING ATTEMPT"):
            kind = None
        elif line and kind:
            fields = line.split(",")
            if len(fields) != len(IBM_COLUMNS):
                raise ValueError("unexpected number of fields in the pattern file")
            out.append((pattern_id, kind, *fields))
    return out


def seal_ibm(con, raw: Path, public: Path, sealed: Path) -> dict:
    trans, patterns = (raw / f for f in IBM_FILES)
    # Ids follow time then a content hash, so raw file order cannot hint at the label.
    content = ", ".join(c for c in IBM_COLUMNS if c != "is_laundering")
    con.execute(
        f"""CREATE OR REPLACE TABLE ibm_raw AS
        SELECT row_number() OVER (ORDER BY ts, md5(concat_ws('|', {content}))) AS txn_id, *
        FROM read_csv({_q(trans)}, header=true, columns={IBM_SCHEMA})"""
    )
    con.execute(
        """CREATE OR REPLACE TABLE ibm AS
        SELECT txn_id, strptime(ts, '%Y/%m/%d %H:%M') AS ts,
               from_bank || '_' || from_acct AS from_account,
               to_bank || '_' || to_acct AS to_account,
               amount_received::DECIMAL(24,6) AS amount_received, receiving_currency,
               amount_paid::DECIMAL(24,6) AS amount_paid, payment_currency, payment_format,
               is_laundering::TINYINT AS is_laundering
        FROM ibm_raw"""
    )
    daily = con.execute("SELECT ts::DATE, count(*) FROM ibm GROUP BY 1 ORDER BY 1").fetchall()
    last_day = last_full_day(daily)
    total = con.execute("SELECT count(*) FROM ibm").fetchone()[0]
    con.execute("CREATE OR REPLACE TABLE kept AS SELECT * FROM ibm WHERE ts::DATE <= ?", [last_day])
    cut = time_cutoffs(con.execute("SELECT ts FROM kept").fetchnumpy()["ts"])
    a, b = (str(t.astype("datetime64[s]")) for t in (cut.validation_start, cut.test_start))
    con.execute(
        f"""CREATE OR REPLACE TABLE ibm_split AS SELECT *,
        CASE WHEN ts < TIMESTAMP '{a}' THEN 'train'
             WHEN ts < TIMESTAMP '{b}' THEN 'validation' ELSE 'test' END AS split FROM kept"""
    )
    rows = {
        split: _copy(
            con,
            f"SELECT * EXCLUDE (split) FROM ibm_split WHERE split = '{split}' ORDER BY txn_id",
            public / f"ibm_{split}.parquet",
        )
        for split in ("train", "validation")
    }
    rows["test"] = _copy(
        con,
        "SELECT * EXCLUDE (split, is_laundering) FROM ibm_split WHERE split='test' ORDER BY txn_id",
        public / "ibm_test_unlabelled.parquet",
    )
    _copy(
        con,
        "SELECT txn_id, is_laundering FROM ibm_split WHERE split = 'test' ORDER BY txn_id",
        sealed / "ibm_test_labels.parquet",
    )

    cols = ", ".join(f"{c} VARCHAR" for c in IBM_COLUMNS)
    con.execute(f"CREATE OR REPLACE TABLE pat (pattern_id INTEGER, pattern_type VARCHAR, {cols})")
    parsed = parse_patterns(patterns)
    if not parsed:
        raise RuntimeError("no patterns parsed; check the pattern file format")
    marks = ", ".join("?" * (len(IBM_COLUMNS) + 2))
    con.executemany(f"INSERT INTO pat VALUES ({marks})", parsed)
    match = " AND ".join(f"p.{c} = r.{c}" for c in IBM_COLUMNS)
    con.execute(
        f"""CREATE OR REPLACE TABLE pattern_tx AS
        SELECT DISTINCT p.pattern_id, p.pattern_type, r.txn_id, coalesce(s.split, 'cut_tail') split
        FROM pat p JOIN ibm_raw r ON {match} LEFT JOIN ibm_split s USING (txn_id)"""
    )
    unmatched = con.execute(
        f"SELECT count(*) FROM pat p WHERE NOT EXISTS (SELECT 1 FROM ibm_raw r WHERE {match})"
    ).fetchone()[0]
    if unmatched:
        raise RuntimeError("some pattern rows match no transaction; check the formats")
    # Written rule: a pattern belongs to a split only if every transaction is inside it.
    # Patterns that cross a boundary are never used as cases, and stay sealed.
    con.execute(
        """CREATE OR REPLACE TABLE pattern_split AS SELECT pattern_id,
        CASE WHEN count(DISTINCT split) = 1 THEN any_value(split) ELSE 'crosses' END AS assigned
        FROM pattern_tx GROUP BY 1"""
    )
    base = "SELECT t.*, assigned FROM pattern_tx t JOIN pattern_split USING (pattern_id)"
    open_splits = "assigned IN ('train', 'validation')"
    _copy(con, f"{base} WHERE {open_splits}", public / "ibm_patterns.parquet")
    _copy(con, f"{base} WHERE NOT ({open_splits})", sealed / "ibm_patterns_sealed.parquet")
    kept = sum(rows.values())
    return {
        "rows": rows,
        "validation_start": a,
        "test_start": b,
        "last_day_kept": str(last_day),
        "tail_rows_cut": total - kept,
        "synthetic": True,
    }


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


DATASETS = {"vesta": (VESTA_FILES, seal_vesta), "ibm": (IBM_FILES, seal_ibm)}


def seal(name: str, raw: Path, public: Path, sealed_root: Path, results: Path) -> dict:
    files, split = DATASETS[name]
    sealed, manifest = sealed_root / name, results / f"split_{name}.json"
    if manifest.exists() or (sealed.exists() and any(sealed.iterdir())):
        raise SystemExit("Already sealed, or a previous run stopped partway. Nothing was changed.")
    if not all((raw / f).is_file() for f in files):
        raise SystemExit(f"Need {files} in {raw}. Nothing was changed.")
    public.mkdir(parents=True, exist_ok=True)
    sealed_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    sealed.mkdir(exist_ok=True, mode=0o700)
    with duckdb.connect() as con:
        con.execute("SET memory_limit = '8GB'")
        result = split(con, raw, public, sealed)
    result["sealed_sha256"] = {p.name: _sha256(p) for p in sorted(sealed.glob("*.parquet"))}
    # Downloaded zips and extra files may hold labels too, so they move with their dataset.
    other_files = {f for key, (fs, _) in DATASETS.items() if key != name for f in fs}
    (sealed / "raw").mkdir()
    for item in sorted(raw.iterdir()):
        if item.name not in other_files:
            shutil.move(item, sealed / "raw" / item.name)
    results.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(result, indent=2) + "\n")
    return result


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=sorted(DATASETS))
    p.add_argument("--raw", type=Path, default=Path("data/raw"))
    p.add_argument("--public", type=Path, default=Path("data/public"))
    p.add_argument("--sealed", type=Path, default=Path.home() / "traceproof-sealed")
    p.add_argument("--results", type=Path, default=Path("results"))
    a = p.parse_args()
    print(json.dumps(seal(a.dataset, a.raw, a.public, a.sealed, a.results), indent=2))


if __name__ == "__main__":
    main()
