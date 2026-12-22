"""Features for the Vesta card-fraud data. Entity features use strictly earlier rows only."""

import duckdb
import numpy as np
import pandas as pd

DAY = 86400
CATEGORICAL = [
    "ProductCD", "card4", "card6", "P_emaildomain", "R_emaildomain", "DeviceType", "DeviceInfo",
    *[f"M{i}" for i in range(1, 10)],
    *[f"id_{i}" for i in (12, 15, 16, 23, 27, 28, 29, 30, 31, 33, 34, 35, 36, 37, 38)],
]  # fmt: skip
FREQUENCY = ["card1", "card2", "card3", "card5", "addr1", "addr2"]
NOT_FEATURES = {"TransactionID", "TransactionDT", "isFraud"}

# The proxy customer is a guess: card and address, plus the day the card seems to have started.
KEYS = """
SELECT TransactionID AS id, TransactionDT AS t, TransactionAmt::DOUBLE AS amt, P_emaildomain AS email,
  card1::VARCHAR AS card,
  card1 || '|' || addr1 AS card_addr,
  card1 || '|' || addr1 || '|' || (floor(TransactionDT / 86400) - D1) AS proxy_customer,
  DeviceInfo || '|' || coalesce(id_30, '') || '|' || coalesce(id_31, '') || '|' || coalesce(id_33, '')
    AS device
FROM {rows}
"""
ENTITIES = ("card", "card_addr", "proxy_customer", "device")
LINKS = (
    ("device", "card"),
    ("card", "device"),
    ("proxy_customer", "email"),
    ("card_addr", "device"),
)
# Entities busier than this are shared by unrelated people, so links through them mean little.
HUB = 2000


def entity_features(con: duckdb.DuckDBPyConnection, rows: str) -> pd.DataFrame:
    """History of each card, address, proxy customer and device, and how they are shared.

    Every window ends one second before the transaction, so rows in the same second and all
    later rows are invisible.
    """
    con.execute(f"CREATE OR REPLACE TEMP TABLE keys AS {KEYS.format(rows=rows)}")
    columns, windows, joins = [], [], []
    for e in ENTITIES:
        by = f"PARTITION BY k.{e} ORDER BY k.t RANGE BETWEEN"
        windows += [
            f"{e}_all AS ({by} UNBOUNDED PRECEDING AND 1 PRECEDING)",
            f"{e}_day AS ({by} {DAY} PRECEDING AND 1 PRECEDING)",
            f"{e}_hour AS ({by} 3600 PRECEDING AND 1 PRECEDING)",
        ]
        known = f"CASE WHEN k.{e} IS NOT NULL THEN"
        columns += [
            f"{known} least(count(*) OVER {e}_all, {HUB}) END AS {e}_past",
            f"{known} least(count(*) OVER {e}_day, {HUB}) END AS {e}_past_day",
            f"{known} least(count(*) OVER {e}_hour, {HUB}) END AS {e}_past_hour",
            f"{known} k.t - max(k.t) OVER {e}_all END AS {e}_since_last",
            f"{known} k.amt / nullif(avg(k.amt) OVER {e}_all, 0) END AS {e}_amount_ratio",
        ]
    for a, b in LINKS:
        name = f"{a}_{b}s"
        joins.append(
            f"""LEFT JOIN (SELECT {a}, {b}, min(t) AS t FROM keys
                WHERE {a} IS NOT NULL AND {b} IS NOT NULL GROUP BY 1, 2) m_{name}
                ON m_{name}.{a} = k.{a} AND m_{name}.{b} = k.{b}"""
        )
        # First time this pair appears: count it once, at that moment.
        columns.append(f"(m_{name}.t = k.t)::INT AS {name}_new")
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE entity AS SELECT k.*, {", ".join(columns)}
        FROM keys k {" ".join(joins)} WINDOW {", ".join(windows)}"""
    )
    degree = []
    for a, b in LINKS:
        name = f"{a}_{b}s"
        con.execute(
            f"""CREATE OR REPLACE TEMP TABLE deg_{name} AS
            WITH pairs AS (SELECT {a} AS k, min(t) AS t FROM keys
                           WHERE {a} IS NOT NULL AND {b} IS NOT NULL GROUP BY {a}, {b}),
                 steps AS (SELECT k, t, sum(count(*)) OVER (PARTITION BY k ORDER BY t) AS n
                           FROM pairs GROUP BY k, t)
            SELECT e.id, CASE WHEN e.{a}_past < {HUB} THEN coalesce(s.n, 0) END AS {name}
            FROM entity e ASOF LEFT JOIN steps s ON s.k = e.{a} AND e.t > s.t"""
        )
        degree.append(f"LEFT JOIN deg_{name} USING (id)")
    frame = con.execute(
        f"SELECT * EXCLUDE (t, amt, email, {', '.join(ENTITIES)}) FROM entity {' '.join(degree)} ORDER BY id"
    ).df()
    return frame.set_index("id").astype("float32")


class TabularEncoder:
    """Category codes and frequencies learned on training rows only."""

    def fit(self, train: pd.DataFrame) -> "TabularEncoder":
        self.codes, self.frequency = {}, {}
        for c in CATEGORICAL:
            values = train[c].dropna().astype(str).value_counts()
            self.codes[c] = {v: i for i, v in enumerate(values.index[values >= 20])}
        for c in [*FREQUENCY, *CATEGORICAL]:
            self.frequency[c] = train[c].astype("string").value_counts(normalize=True).to_dict()
        self.numeric = [c for c in train.columns if c not in NOT_FEATURES and c not in CATEGORICAL]
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        out = {c: pd.to_numeric(df[c]).astype("float32") for c in self.numeric}
        for c in CATEGORICAL:
            text = df[c].astype("string")
            out[f"{c}_code"] = text.map(self.codes[c]).fillna(-1).astype("float32")
        for c, table in self.frequency.items():
            out[f"{c}_freq"] = df[c].astype("string").map(table).fillna(0).astype("float32")
        amount = df["TransactionAmt"].astype("float64")
        out["amount_cents"] = (amount * 1000 % 1000).round().astype("float32")
        out["hour"] = (df["TransactionDT"] // 3600 % 24).astype("float32")
        return pd.DataFrame(out, index=df.index).replace([np.inf, -np.inf], np.nan)
