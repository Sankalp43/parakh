"""Local history in SQLite, so you can see how a test changes across reports. Nothing leaves the device."""
import hashlib
import json
import os
import sqlite3
from pathlib import Path

DB = Path(os.environ.get("PARAKH_DB", Path.home() / ".parakh" / "history.db"))


def _conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("""create table if not exists reports(
        id integer primary key, file_hash text unique, label text, date text, sex text, age integer, added text default current_timestamp)""")
    c.execute("""create table if not exists results(
        report_id integer, test_id text, value real, unit text, canonical_value real, canonical_unit text,
        status text, ref_low real, ref_high real, primary key(report_id, test_id))""")
    return c


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def save(analysis, path, label=None, date=None):
    c = _conn()
    h = file_hash(path)
    date = date or analysis.get("date") or ""
    cur = c.execute("insert or ignore into reports(file_hash,label,date,sex,age) values(?,?,?,?,?)",
                    (h, label or Path(path).name, date, analysis.get("sex"), analysis.get("age")))
    rid = cur.lastrowid if cur.rowcount else c.execute("select id from reports where file_hash=?", (h,)).fetchone()[0]
    if date:
        c.execute("update reports set date=? where id=?", (date, rid))
    for r in analysis["results"]:
        c.execute("insert or replace into results values(?,?,?,?,?,?,?,?,?)",
                  (rid, r["test_id"], r["value"], r["unit"], r["canonical_value"], r["canonical_unit"],
                   r["status"], r["ref_low"], r["ref_high"]))
    c.commit()
    c.close()
    return rid


def history(test_id):
    c = _conn()
    rows = c.execute("""select r.date, r.label, x.canonical_value, x.canonical_unit, x.status, x.value, x.unit
                        from results x join reports r on r.id=x.report_id
                        where x.test_id=? order by r.date""", (test_id,)).fetchall()
    c.close()
    return [dict(zip(["date", "label", "value", "unit", "status", "printed_value", "printed_unit"], r)) for r in rows]


def reports():
    c = _conn()
    rows = c.execute("select id, date, label, (select count(*) from results where report_id=reports.id) from reports order by date").fetchall()
    c.close()
    return [dict(zip(["id", "date", "label", "n_results"], r)) for r in rows]


def tests_with_history(min_points=2):
    c = _conn()
    rows = c.execute("select test_id, count(*) from results group by test_id having count(*)>=?", (min_points,)).fetchall()
    c.close()
    return [r[0] for r in rows]


def changes(analysis, path):
    """Compare this report to the most recent earlier value of each test."""
    h = file_hash(path)
    c = _conn()
    out = []
    me = c.execute("select date from reports where file_hash=?", (h,)).fetchone()
    my_date = (me[0] if me else analysis.get("date")) or "9999"
    for r in analysis["results"]:
        prev = c.execute("""select r.date, x.canonical_value from results x join reports r on r.id=x.report_id
                            where x.test_id=? and r.file_hash!=? and r.date<=? order by r.date desc limit 1""",
                         (r["test_id"], h, my_date)).fetchone()
        if prev and prev[1] is not None and r["canonical_value"] is not None:
            out.append({"test_id": r["test_id"], "name": r["name"], "before": prev[1], "before_date": prev[0],
                        "now": r["canonical_value"], "unit": r["canonical_unit"]})
    c.close()
    return out


def clear():
    if DB.exists():
        DB.unlink()
