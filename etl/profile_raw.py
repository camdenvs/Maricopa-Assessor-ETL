"""Profile the raw Maricopa Assessor files before designing the schema.

Reads each file exactly as delivered: every field stays a string, with no type
inference and no "NA"/"null" -> missing conversion. Reports per-column
completeness, cardinality, lengths, character-shape patterns and unusual
characters, plus parcel-number duplication and overlap between the two files.

Columns that may hold personal details (any column whose name contains "name"
or "addr") never have their values printed. For those, only counts and
collapsed shape patterns are shown.

Usage (from the repo root):
    python etl/profile_raw.py                      # both files, print to stdout
    python etl/profile_raw.py --file sales         # one file
    python etl/profile_raw.py --out profile.md     # also write the report to a file
"""
import argparse
import sys
import time
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"

FILES = {
    "residential": {
        "path": RAW_DIR / "Residential Master" / "Data" / "Residential_Master.txt",
        "parcel_col": "ParcelNumber",
    },
    "sales": {
        "path": RAW_DIR / "Sales Affidavits" / "Data" / "Sales_Affidavits.txt",
        "parcel_col": "PARCELNUMBER",
    },
}

# File-format facts found by inspecting the raw bytes:
ENCODING = "latin-1"   # not valid UTF-8; non-ASCII bytes are single-byte Latin-1 (e.g. 0xC9 = É)
RECORD_SEP = b"\r\n"   # records end in CRLF; a bare LF can appear *inside* a field
FIELD_SEP = "|"        # no quoting convention: literal " characters are data
CHUNK_ROWS = 100_000   # rows per batch; keeps memory bounded

# Maps letters -> "A" and digits -> "9", so "85004-1234" becomes "99999-9999".
SHAPE_TABLE = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    "A" * 52 + "9" * 10,
)


def is_sensitive(column):
    low = column.lower()
    return "name" in low or "addr" in low


def iter_records(path):
    """Yield (line_number, record) pairs, splitting only on CRLF.

    Python's line iteration and pandas' parser both treat a bare LF as end of
    row, which would cut a record in two. Splitting on CRLF ourselves keeps an
    embedded LF inside its field. line_number is the physical line the record
    starts on, so problems can be found in the raw file.
    """
    line_no = 1
    buf = b""
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            buf += block
            # The last piece may be a partial record; carry it into the next block.
            *records, buf = buf.split(RECORD_SEP)
            for rec in records:
                yield line_no, rec.decode(ENCODING)
                line_no += 1 + rec.count(b"\n")
    if buf:
        yield line_no, buf.decode(ENCODING)


def count_values(path):
    """Return (columns, value counts per column, row count, malformed records).

    Instead of holding the whole file in memory, each batch of rows is reduced
    to per-column value counts, which are summed across batches. Every
    statistic in the report is computed from those counts.
    """
    records = iter_records(path)
    _, header = next(records)
    columns = header.split(FIELD_SEP)
    counts = {c: pd.Series(dtype="int64") for c in columns}
    malformed = []  # (line_number, field_count): reported, never silently dropped
    rows = 0
    batch = []

    def flush():
        frame = pd.DataFrame(batch, columns=columns)
        for c in columns:
            counts[c] = counts[c].add(frame[c].value_counts(), fill_value=0)
        batch.clear()

    for line_no, rec in records:
        fields = rec.split(FIELD_SEP)
        if len(fields) != len(columns):
            malformed.append((line_no, len(fields)))
            continue
        batch.append(fields)
        rows += 1
        if len(batch) >= CHUNK_ROWS:
            flush()
    if batch:
        flush()
    return columns, {c: s.astype("int64") for c, s in counts.items()}, rows, malformed


def column_stats(vc, sensitive, top):
    """Statistics for one column, computed from its value counts.

    Each check runs once per distinct value and is weighted by that value's
    count, which is much cheaper than checking every row.
    """
    d = pd.DataFrame({"value": vc.index.astype(str), "n": vc.to_numpy()})
    v = d["value"]
    stripped = v.str.strip()
    nonempty = v != ""

    def rows_where(mask):
        return int(d.loc[mask, "n"].sum())

    lengths = v[nonempty].str.len()
    shape = v.str.translate(SHAPE_TABLE)
    if sensitive:
        # Collapse runs ("AAAAA" -> "A+") so patterns can't reveal value lengths.
        shape = shape.str.replace(r"(.)\1+", r"\1+", regex=True)
    patterns = d.groupby(shape)["n"].sum().sort_values(ascending=False).head(top)

    return {
        "empty": rows_where(~nonempty),
        "blank": rows_where(nonempty & (stripped == "")),
        "padded": rows_where((stripped != "") & (stripped != v)),
        "distinct": int(nonempty.sum()),
        "len": f"{lengths.min()}–{lengths.max()}" if len(lengths) else "–",
        "tab": rows_where(v.str.contains("\t", regex=False)),
        "quote": rows_where(v.str.contains('"', regex=False)),
        "newline": rows_where(v.str.contains(r"[\r\n]", regex=True)),
        "non_ascii": rows_where(v.str.contains(r"[^\x00-\x7f]", regex=True)),
        "patterns": list(patterns.items()),
        "values": None if sensitive else list(d.nlargest(top, "n").itertuples(index=False)),
    }


def fmt_value(v):
    return "(empty)" if v == "" else f"`{v!r}`"


def report_file(name, spec, top, out):
    start = time.perf_counter()
    columns, counts, rows, malformed = count_values(spec["path"])
    stats = {c: column_stats(counts[c], is_sensitive(c), top) for c in columns}
    elapsed = time.perf_counter() - start

    out.append(f"## {name}: `{spec['path'].name}`\n")
    out.append(f"- Data rows: {rows:,}")
    out.append(f"- Columns: {len(columns)}")
    out.append(f"- Malformed records (field count ≠ {len(columns)}): {len(malformed):,}")
    for line_no, n in malformed[:20]:
        out.append(f"  - line {line_no:,}: {n} fields")
    out.append(f"- Profile time: {elapsed:.1f}s\n")

    out.append("### Column summary\n")
    out.append("Counts are rows. *Blank* = whitespace only. *Padded* = leading/trailing "
               "whitespace around a value. *Distinct* excludes empty.\n")
    out.append("| column | empty | blank | padded | distinct | length | tab | quote | newline | non-ASCII |")
    out.append("|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|")
    for c in columns:
        s = stats[c]
        flag = " 🔒" if is_sensitive(c) else ""
        out.append(f"| {c}{flag} | {s['empty']:,} | {s['blank']:,} | {s['padded']:,} | "
                   f"{s['distinct']:,} | {s['len']} | {s['tab']:,} | {s['quote']:,} | "
                   f"{s['newline']:,} | {s['non_ascii']:,} |")
    out.append("\n🔒 = values masked; patterns collapsed (`A+` = run of letters, `9+` = run of digits).\n")

    out.append("### Top patterns and values\n")
    for c in columns:
        s = stats[c]
        pats = " · ".join(f"{fmt_value(p)} {n:,}" for p, n in s["patterns"])
        out.append(f"**{c}**")
        out.append(f"- patterns: {pats}")
        if s["values"] is not None:
            vals = " · ".join(f"{fmt_value(r.value)} {r.n:,}" for r in s["values"])
            out.append(f"- values: {vals}")
        out.append("")

    return counts[spec["parcel_col"]]


def report_parcels(parcels, out):
    """Duplicates per file and overlap between files.

    The "normalized" overlap (uppercase, keep only letters and digits) is an
    exploratory comparison to show whether format differences matter. It is not
    a decision about how to normalize parcel numbers.
    """
    out.append("## Parcel numbers\n")
    out.append("| file | rows | distinct parcels | parcels on >1 row | max rows for one parcel |")
    out.append("|---|--:|--:|--:|--:|")
    for name, vc in parcels.items():
        vc = vc[vc.index != ""]
        out.append(f"| {name} | {int(vc.sum()):,} | {len(vc):,} | {int((vc > 1).sum()):,} | {int(vc.max()):,} |")
    out.append("")

    if set(parcels) != {"residential", "sales"}:
        return

    def keys(vc, normalize):
        idx = pd.Series(vc.index[vc.index != ""].astype(str))
        if normalize:
            idx = idx.str.upper().str.replace(r"[^A-Z0-9]", "", regex=True)
        return set(idx)

    out.append("| comparison | sales parcels found in residential | residential parcels with ≥1 sale |")
    out.append("|---|--:|--:|")
    for label, normalize in (("exact match", False), ("normalized (exploratory)", True)):
        res, sal = keys(parcels["residential"], normalize), keys(parcels["sales"], normalize)
        both = len(res & sal)
        out.append(f"| {label} | {both:,} of {len(sal):,} | {both:,} of {len(res):,} |")
    out.append("")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", choices=[*FILES, "all"], default="all")
    parser.add_argument("--top", type=int, default=5, help="patterns/values to show per column")
    parser.add_argument("--out", type=Path, help="also write the markdown report to this path")
    args = parser.parse_args()

    names = list(FILES) if args.file == "all" else [args.file]
    out = ["# Raw data profile\n", "Generated by `etl/profile_raw.py`.\n"]
    parcels = {n: report_file(n, FILES[n], args.top, out) for n in names}
    report_parcels(parcels, out)

    text = "\n".join(out)
    # Windows consoles default to cp1252, which can't print every Latin-1 character.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
