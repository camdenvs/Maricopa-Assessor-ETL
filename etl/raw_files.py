"""The raw source files: where they are, their format, and how to parse them.

Shared by the profiler and the staging loader so both read the files the same way.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"

FILES = {
    "residential": {
        "path": RAW_DIR / "Residential Master" / "Data" / "Residential_Master.txt",
        "table": "residential_master",
        "parcel_col": "ParcelNumber",
    },
    "sales": {
        "path": RAW_DIR / "Sales Affidavits" / "Data" / "Sales_Affidavits.txt",
        "table": "sales_affidavits",
        "parcel_col": "PARCELNUMBER",
    },
}

# File-format facts found by inspecting the raw bytes:
ENCODING = "latin-1"   # not valid UTF-8; non-ASCII bytes are single-byte Latin-1 (e.g. 0xC9 = É)
RECORD_SEP = b"\r\n"   # records end in CRLF; a bare LF can appear *inside* a field
FIELD_SEP = "|"        # no quoting convention: literal " characters are data


def iter_records(path):
    """Yield (line_number, record) pairs, splitting only on CRLF.

    Python's line iteration and pandas' parser both treat a bare LF as end of
    row, which would cut a record in two. Splitting on CRLF ourselves keeps an
    embedded LF inside its field. line_number is the physical line the record
    starts on, so problems can be found in the raw file. The header is the
    first record yielded.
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
