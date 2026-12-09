"""Manuscript numbers as LaTeX macros generated from result/tables/*.csv (AGENTS.md, Generated Outputs).

Each Number names one cell of one CSV and how to show it, and the generated file
keeps that source as a comment above the macro. Rounding is half-up in decimal,
from the text in the CSV: in binary floating point round(2.675, 2) is 2.67. A
value exactly halfway at the shown digit is refused unless the Number is marked
exact, because a CSV written with fixed decimals may already have rounded it.
"""

import csv
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

MACRO_NAME = re.compile(r"[A-Za-z]+")
ROUNDING = re.compile(r"int|text|(dec|pct|sci)([0-9])")
NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?")
MINUS = r"\ensuremath{-}"  # the same minus sign in running text and in math
THOUSANDS = "{,}"  # the thousands separator; set "" if the journal uses none
TEX_SPECIALS = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "%": r"\%",
    "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}
HEADER = "% Generated from result/tables/*.csv by scripts/make_numbers.py (make numbers). Do not edit by hand."


@dataclass(frozen=True)
class Number:
    """Column `column` of the one row of result/tables/<csv> that matches `where`.

    rounding: "int" (must be integral), "decN" (N decimals), "pctN" (a fraction
    times 100 with N decimals, no % sign), "sciN" (scientific notation with N
    mantissa decimals, for small p-values or rates that decN would round to 0)
    or "text" (escaped, not rounded).
    exact: the CSV value is not itself rounded (a count, k/n), so an exact half
    rounds up instead of being refused.
    """

    macro: str
    csv: str
    where: dict = field(hash=False)
    column: str
    rounding: str
    exact: bool = False


def read_cell(number: Number, table_dir: Path) -> str:
    path = (table_dir / number.csv).resolve()
    assert path.is_relative_to(table_dir.resolve()), f"{number.macro}: {number.csv} is outside {table_dir}"
    assert path.is_file(), f"{number.macro}: {path} is missing; run the analysis that writes it"
    # utf-8-sig also reads the byte-order mark that Excel and pandas(encoding="utf-8-sig") write.
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields):
            raise ValueError(f"{number.macro}: duplicate column names in {number.csv}: {fields}")
        absent = [name for name in (*number.where, number.column) if name not in fields]
        assert not absent, f"{number.macro}: {number.csv} has no column {absent}"
        rows = [row for row in reader if all(row[key] == value for key, value in number.where.items())]
    assert len(rows) == 1, f"{number.macro}: {number.where} matches {len(rows)} rows of {number.csv}; need exactly one"
    value = rows[0][number.column]
    assert value not in (None, ""), f"{number.macro}: {number.csv} {number.where} {number.column} is empty"
    return value


def format_value(raw: str, rounding: str, *, exact: bool = False) -> str:
    match = ROUNDING.fullmatch(rounding)
    assert match, f"Unknown rounding {rounding!r}: int, decN, pctN, sciN or text"
    if rounding == "text":
        return "".join(TEX_SPECIALS.get(char, char) for char in raw)
    assert NUMBER.fullmatch(raw.strip()), f"Not a finite number: {raw!r}"
    value = Decimal(raw.strip())
    assert rounding != "int" or value == value.to_integral_value(), f"{raw!r} is not an integer"
    digits = 0 if rounding == "int" else int(match.group(2))
    quant = Decimal(1).scaleb(-digits)
    if match.group(1) == "sci":
        assert not value.is_zero(), f"{raw!r} is zero: sciN needs a non-zero value"
        exponent = value.adjusted()
        mantissa = value.scaleb(-exponent)
        halfway = (mantissa.scaleb(digits) % 1).copy_abs() == Decimal("0.5")
        assert exact or not halfway, (
            f"{raw!r} is exactly halfway at {digits} mantissa decimals: write full precision, or mark exact"
        )
        rounded = mantissa.quantize(quant, rounding=ROUND_HALF_UP)
        if abs(rounded) >= 10:
            rounded = rounded.scaleb(-1).quantize(quant, rounding=ROUND_HALF_UP)
            exponent += 1
        sign = "-" if rounded < 0 else ""
        return rf"\ensuremath{{{sign}{abs(rounded):f} \times 10^{{{exponent}}}}}"
    if match.group(1) == "pct":
        value *= 100
    halfway = (value.scaleb(digits) % 1).copy_abs() == Decimal("0.5")
    assert exact or not halfway, (
        f"{raw!r} is exactly halfway at {digits} decimals: write the CSV at full precision, or mark the Number exact"
    )
    rounded = value.quantize(quant, rounding=ROUND_HALF_UP)
    assert not (rounded.is_zero() and value < 0), f"{raw!r} would be shown as -0: show more decimals"
    integer, point, fraction = f"{abs(rounded):f}".partition(".")
    return (MINUS if rounded < 0 else "") + f"{int(integer):,}".replace(",", THOUSANDS) + point + fraction


def render(numbers: list[Number], table_dir: Path) -> str:
    names = [number.macro for number in numbers]
    bad = sorted({name for name in names if not MACRO_NAME.fullmatch(name) or names.count(name) > 1})
    assert not bad, f"Macro names must be letters only and unique: {bad}"
    lines = [HEADER]
    for number in numbers:
        where = ";".join(f"{key}={value}" for key, value in number.where.items())
        value = format_value(read_cell(number, table_dir), number.rounding, exact=number.exact)
        lines += [f"% {number.csv} [{where}] {number.column}, {number.rounding}", f"\\newcommand{{\\{number.macro}}}{{{value}}}"]
    return "\n".join(lines) + "\n"


def write(numbers: list[Number], table_dir: Path, path: Path) -> bool:
    """Write path only when its content changes; return whether it did."""
    content = render(numbers, table_dir)
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    # A concurrent TeX build may be reading the previous complete macro file.
    with TemporaryDirectory(dir=path.parent) as staging:
        temporary = Path(staging) / path.name
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)
    return True
