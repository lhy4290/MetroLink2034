"""Read and update registry/*.csv without disturbing encoding (UTF-8 BOM, CRLF) or columns."""
import csv
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(name, root=ROOT):
    with (Path(root) / "registry" / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames), list(reader)


def write(name, fields, rows, root=ROOT):
    path = Path(root) / "registry" / f"{name}.csv"
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fields, lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def upsert(name, key, records, root=ROOT):
    """Update rows matching `key`, append the others. Unknown columns raise."""
    fields, rows = read(name, root)
    by_key = {r[key]: r for r in rows}
    for rec in records:
        unknown = set(rec) - set(fields)
        if unknown:
            raise KeyError(f"{name}: unknown columns {sorted(unknown)}")
        if not rec.get(key):
            raise ValueError(f"{name}: missing {key}")
        row = by_key.get(rec[key])
        if row is None:
            row = dict.fromkeys(fields, "")
            rows.append(row)
            by_key[rec[key]] = row
        row.update({k: "" if v is None else str(v) for k, v in rec.items()})
    write(name, fields, rows, root)
