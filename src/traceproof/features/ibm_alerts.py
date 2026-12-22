"""Account-day features for the IBM (synthetic) alert detector.

One row is one account on one day, scored at the end of that day. Every feature uses that
day and earlier days only. Amounts are divided by the currency's median payment, fitted on
training data, so currencies are never added together directly.
"""

FEATURES = """
WITH sized AS (
  SELECT t.*, t.ts::DATE AS day, t.from_account = t.to_account AS is_self,
         t.amount_paid / coalesce(p.med, 1) AS paid, t.amount_received / coalesce(r.med, 1) AS got
  FROM {tx} t LEFT JOIN {medians} p ON p.currency = t.payment_currency
              LEFT JOIN {medians} r ON r.currency = t.receiving_currency),
degree AS (
  SELECT day, account, max(fan_in) AS fan_in, max(fan_out) AS fan_out FROM (
    SELECT day, to_account AS account, count(DISTINCT from_account) AS fan_in, 0 AS fan_out
    FROM sized WHERE NOT is_self GROUP BY ALL
    UNION ALL
    SELECT day, from_account, 0, count(DISTINCT to_account) FROM sized WHERE NOT is_self GROUP BY ALL
  ) GROUP BY ALL),
legs AS (
  SELECT day, ts, to_account AS account, from_account AS other, 1 AS is_in, got AS size,
         is_self, payment_format, payment_currency <> receiving_currency AS fx,
         receiving_currency AS currency FROM sized
  UNION ALL
  SELECT day, ts, from_account, to_account, 0, paid, is_self, payment_format,
         payment_currency <> receiving_currency, payment_currency FROM sized WHERE NOT is_self),
today AS (
  SELECT l.day, l.account,
    count(*) FILTER (is_in = 1 AND NOT is_self) AS n_in,
    count(*) FILTER (is_in = 0) AS n_out,
    count(*) FILTER (is_self) AS n_self,
    count(DISTINCT other) FILTER (is_in = 1 AND NOT is_self) AS sources,
    count(DISTINCT other) FILTER (is_in = 0) AS destinations,
    count(DISTINCT currency) AS currencies,
    count(*) FILTER (fx) AS n_fx,
    coalesce(sum(size) FILTER (is_in = 1 AND NOT is_self), 0)::DOUBLE AS size_in,
    coalesce(sum(size) FILTER (is_in = 0), 0)::DOUBLE AS size_out,
    coalesce(max(size) FILTER (NOT is_self), 0)::DOUBLE AS size_max,
    count(*) FILTER (payment_format = 'ACH') AS n_ach,
    count(*) FILTER (payment_format = 'Cheque') AS n_cheque,
    count(*) FILTER (payment_format = 'Credit Card') AS n_card,
    count(*) FILTER (payment_format = 'Cash') AS n_cash,
    count(*) FILTER (payment_format = 'Wire') AS n_wire,
    count(*) FILTER (payment_format = 'Bitcoin') AS n_bitcoin,
    count(*) FILTER (payment_format = 'Reinvestment') AS n_reinvest,
    date_diff('minute', min(ts) FILTER (is_in = 1 AND NOT is_self),
              max(ts) FILTER (is_in = 0)) AS minutes_in_to_out,
    max(d.fan_in) FILTER (NOT is_self) AS other_fan_in,
    max(d.fan_out) FILTER (NOT is_self) AS other_fan_out,
    avg(d.fan_in + d.fan_out) FILTER (NOT is_self) AS other_degree
  FROM legs l LEFT JOIN degree d ON d.account = l.other AND d.day = l.day GROUP BY ALL),
first_met AS (
  SELECT account, other, min(day) AS day FROM legs WHERE NOT is_self GROUP BY ALL),
met AS (SELECT account, day, count(*) AS new_others FROM first_met GROUP BY ALL)
SELECT t.*, coalesce(m.new_others, 0) AS new_others,
  t.size_out / nullif(t.size_in, 0) AS pass_through,
  coalesce(sum(t.n_in + t.n_out) OVER past, 0)::BIGINT AS past_txns,
  coalesce(sum(t.size_in) OVER past, 0) AS past_size_in,
  coalesce(sum(t.size_out) OVER past, 0) AS past_size_out,
  coalesce(max(t.size_max) OVER past, 0) AS past_size_max,
  coalesce(sum(m.new_others) OVER past, 0)::BIGINT AS past_others,
  count(*) OVER past AS past_active_days,
  date_diff('day', lag(t.day) OVER (PARTITION BY t.account ORDER BY t.day), t.day) AS days_since
FROM today t LEFT JOIN met m USING (account, day)
WINDOW past AS (PARTITION BY t.account ORDER BY t.day
                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
"""


def fit_medians(con, train: str, out: str) -> None:
    con.execute(
        f"""CREATE OR REPLACE TABLE {out} AS SELECT payment_currency AS currency,
        median(amount_paid)::DOUBLE AS med FROM {train} GROUP BY 1"""
    )


def build(con, tx: str, medians: str, out: str) -> None:
    con.execute(f"CREATE OR REPLACE TABLE {out} AS {FEATURES.format(tx=tx, medians=medians)}")
