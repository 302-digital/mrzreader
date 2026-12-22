"""MRZ parsing per ICAO 9303: TD1, TD2, TD3, MRV-A / MRV-B visas.

The module is OCR-independent: it takes MRZ lines and returns fields,
check digit results and a list of automatic corrections.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from datetime import date

ALLOWED = re.compile(r"[^A-Z0-9<]")

# Typical OCR confusions for the OCR-B font
TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1", "Z": "2",
            "S": "5", "B": "8", "G": "6", "T": "7"}
TO_ALPHA = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G"}
AMBIGUOUS = {"O": "0", "0": "O", "I": "1", "1": "I", "B": "8", "8": "B",
             "S": "5", "5": "S", "Z": "2", "2": "Z", "G": "6", "6": "G"}

FORMATS = {
    "TD1": (3, 30),
    "TD2": (2, 36),
    "TD3": (2, 44),
    "MRVA": (2, 44),
    "MRVB": (2, 36),
}


def char_value(c: str) -> int:
    if c.isdigit():
        return int(c)
    if "A" <= c <= "Z":
        return ord(c) - ord("A") + 10
    return 0  # '<' and everything else


def check_digit(data: str) -> str:
    weights = (7, 3, 1)
    return str(sum(char_value(c) * weights[i % 3] for i, c in enumerate(data)) % 10)


def is_valid(data: str, cd: str) -> bool:
    # An empty field (only '<') with check digit '<' or '0' is valid
    if cd == "<":
        return set(data) <= {"<"}
    return check_digit(data) == cd


def clean_line(line: str) -> str:
    line = line.upper().replace(" ", "")
    line = line.replace("«", "<<").replace("‹", "<").replace("€", "<")
    return ALLOWED.sub("", line)


def _fix(s: str, mapping: dict[str, str]) -> str:
    return "".join(mapping.get(c, c) for c in s)


def _num(s: str) -> str:
    return _fix(s, TO_DIGIT)


def _alpha(s: str) -> str:
    return _fix(s, TO_ALPHA)


def parse_date(yymmdd: str, kind: str, today: date | None = None) -> str | None:
    if not re.fullmatch(r"\d{6}", yymmdd):
        return None
    today = today or date.today()
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    if kind == "birth":
        # a birth date cannot be in the future
        year = 2000 + yy if 2000 + yy <= today.year else 1900 + yy
    else:
        # expiry date: nearest century, at most +50 years ahead
        year = 2000 + yy if 2000 + yy <= today.year + 50 else 1900 + yy
    try:
        return date(year, mm, dd).isoformat()
    except ValueError:
        return None


# The filler '<' is often misread as K, C or G. Three or more of these letters
# at the very end of the name field are a misread filler tail, not a name.
NOISE_TAIL = re.compile(r"<*[KCG]{3,}$")
# One such letter standing alone between the name and the filler: IVAN<K<<<<
NOISE_LETTER = re.compile(r"(?<=[A-Z])<[KCG]$")


def _split_name(s: str) -> tuple[str, str]:
    surname, _, given = s.partition("<<")
    return surname.replace("<", " ").strip(), given.replace("<", " ").strip()


def parse_name(s: str, corrections: list[Correction] | None = None) -> tuple[str, str]:
    """Split the name field into surname and given names.

    Name parts are joined by '<' and surname/given names by '<<', so a run of
    three or more '<' can only be filler: anything after it is OCR noise.
    Fillers misread as K, C or G are removed as well, and since the name has
    no check digit to confirm it, every such removal is reported in
    `corrections`. A name that really ends in K, C or G right before a fully
    misread filler tail loses those letters too: the two cannot be told apart.
    """
    head, filler, _ = _alpha(s).partition("<<<")
    head = head.rstrip("<")
    name = head
    tail = NOISE_TAIL.search(name)
    if tail and tail.start() > 0:
        name = name[:tail.start()]
        filler = True
    if filler:
        name = NOISE_LETTER.sub("", name)
    result = _split_name(name)
    if corrections is not None and name != head:
        for key, before, after in zip(NAME_FIELDS, _split_name(head), result):
            if before != after:
                corrections.append(Correction(key, before, after))
    return result


NAME_FIELDS = ("surname", "given_names")


def _strip(s: str) -> str:
    return s.replace("<", " ").strip()


@dataclass
class Correction:
    field: str
    original: str
    corrected: str


@dataclass
class MRZResult:
    format: str
    lines: list[str]
    fields: dict[str, str | None]
    checks: dict[str, bool]
    corrections: list[Correction] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    @property
    def score(self) -> float:
        if not self.checks:
            return 0.0
        return sum(self.checks.values()) / len(self.checks)

    def to_dict(self) -> dict:
        return {
            "format": self.format,
            "valid": self.valid,
            "score": round(self.score, 3),
            "lines": self.lines,
            "fields": self.fields,
            "checks": self.checks,
            "corrections": [c.__dict__ for c in self.corrections],
        }


def correct_alnum(value: str, cd: str, name: str, corrections: list[Correction]) -> str:
    """Swap ambiguous characters (O/0, I/1, ...) until the check digit matches.

    A fix is accepted only if it is the single candidate with the fewest
    swaps; otherwise the value is left unchanged.
    """
    if not cd.isdigit() or is_valid(value, cd):
        return value
    positions = [i for i, c in enumerate(value) if c in AMBIGUOUS]
    if len(positions) > 8:
        return value
    for n in range(1, len(positions) + 1):
        found = []
        for combo in itertools.combinations(positions, n):
            chars = list(value)
            for i in combo:
                chars[i] = AMBIGUOUS[chars[i]]
            cand = "".join(chars)
            if is_valid(cand, cd):
                found.append(cand)
        if len(found) == 1:
            corrections.append(Correction(name, value, found[0]))
            return found[0]
        if found:  # several equally likely candidates: do not guess
            return value
    return value


def _common_tail(fields: dict, checks: dict, corrections: list[Correction], line: str):
    """Second line of TD2/TD3/MRV: shared layout."""
    doc = line[0:9]
    doc_cd = _num(line[9])
    doc = correct_alnum(doc, doc_cd, "document_number", corrections)
    dob, dob_cd = _num(line[13:19]), _num(line[19])
    exp, exp_cd = _num(line[21:27]), _num(line[27])

    fields.update(
        document_number=_strip(doc),
        nationality=_strip(_alpha(line[10:13])),
        birth_date=parse_date(dob, "birth"),
        birth_date_raw=dob,
        sex=_sex(line[20]),
        expiry_date=parse_date(exp, "expiry"),
        expiry_date_raw=exp,
    )
    checks["document_number"] = is_valid(doc, doc_cd)
    checks["birth_date"] = is_valid(dob, dob_cd)
    checks["expiry_date"] = is_valid(exp, exp_cd)
    return doc, doc_cd, dob, dob_cd, exp, exp_cd


def _sex(c: str) -> str | None:
    c = {"H": "M", "P": "F", "K": "<"}.get(c, c)
    return {"M": "M", "F": "F"}.get(c, "X" if c in "<X" else None)


def parse_td3(l1: str, l2: str, visa: bool = False) -> MRZResult:
    fields: dict = {}
    checks: dict = {}
    corr: list[Correction] = []
    surname, given = parse_name(l1[5:44], corr)
    fields.update(
        document_code=_strip(_alpha(l1[0:2])),
        issuing_country=_strip(_alpha(l1[2:5])),
        surname=surname,
        given_names=given,
    )
    doc, doc_cd, dob, dob_cd, exp, exp_cd = _common_tail(fields, checks, corr, l2)
    if visa:
        fields["optional_data"] = _strip(l2[28:44])
        fmt = "MRVA"
    else:
        pn, pn_cd = l2[28:42], _num(l2[42])
        comp_cd = _num(l2[43])
        fields["personal_number"] = _strip(pn)
        checks["personal_number"] = is_valid(pn, pn_cd) or (set(pn) <= {"<"} and pn_cd in "<0")
        composite = doc + doc_cd + dob + dob_cd + exp + exp_cd + pn + pn_cd
        checks["composite"] = is_valid(composite, comp_cd)
        fmt = "TD3"
    return MRZResult(fmt, [l1, l2], fields, checks, corr)


def parse_td2(l1: str, l2: str, visa: bool = False) -> MRZResult:
    fields: dict = {}
    checks: dict = {}
    corr: list[Correction] = []
    surname, given = parse_name(l1[5:36], corr)
    fields.update(
        document_code=_strip(_alpha(l1[0:2])),
        issuing_country=_strip(_alpha(l1[2:5])),
        surname=surname,
        given_names=given,
    )
    doc, doc_cd, dob, dob_cd, exp, exp_cd = _common_tail(fields, checks, corr, l2)
    if visa:
        fields["optional_data"] = _strip(l2[28:36])
        fmt = "MRVB"
    else:
        opt = l2[28:35]
        fields["optional_data"] = _strip(opt)
        composite = doc + doc_cd + dob + dob_cd + exp + exp_cd + opt
        checks["composite"] = is_valid(composite, _num(l2[35]))
        fmt = "TD2"
    return MRZResult(fmt, [l1, l2], fields, checks, corr)


def parse_td1(l1: str, l2: str, l3: str) -> MRZResult:
    fields: dict = {}
    checks: dict = {}
    corr: list[Correction] = []
    doc, doc_cd, opt1 = l1[5:14], l1[14], l1[15:30]
    if doc_cd == "<" and opt1.strip("<"):
        # Long document number: it continues in optional data 1,
        # and its last significant digit is the check digit (ICAO 9303-5, 4.2.4)
        ext = opt1.split("<", 1)[0]
        full_doc, doc_cd = doc + ext[:-1], ext[-1:]
        doc_ok = is_valid(full_doc, doc_cd)
        doc_value, opt1_value = full_doc, opt1[len(ext):]
    else:
        doc_cd = _num(doc_cd)
        doc = correct_alnum(doc, doc_cd, "document_number", corr)
        doc_ok = is_valid(doc, doc_cd)
        doc_value, opt1_value = doc, opt1

    dob, dob_cd = _num(l2[0:6]), _num(l2[6])
    exp, exp_cd = _num(l2[8:14]), _num(l2[14])
    opt2 = l2[18:29]
    surname, given = parse_name(l3, corr)
    fields.update(
        document_code=_strip(_alpha(l1[0:2])),
        issuing_country=_strip(_alpha(l1[2:5])),
        document_number=_strip(doc_value),
        optional_data_1=_strip(opt1_value),
        birth_date=parse_date(dob, "birth"),
        birth_date_raw=dob,
        sex=_sex(l2[7]),
        expiry_date=parse_date(exp, "expiry"),
        expiry_date_raw=exp,
        nationality=_strip(_alpha(l2[15:18])),
        optional_data_2=_strip(opt2),
        surname=surname,
        given_names=given,
    )
    checks["document_number"] = doc_ok
    checks["birth_date"] = is_valid(dob, dob_cd)
    checks["expiry_date"] = is_valid(exp, exp_cd)
    # the composite covers the original l1[5:30] zone (with the corrected number)
    l1_zone = (doc if l1[14] != "<" else l1[5:14]) + l1[14:30]
    composite = l1_zone + dob + dob_cd + exp + exp_cd + opt2
    checks["composite"] = is_valid(composite, _num(l2[29]))
    return MRZResult("TD1", [l1, l2, l3], fields, checks, corr)


def _fit(line: str, length: int) -> str:
    return line[:length].ljust(length, "<")


def parse_lines(lines: list[str], fmt: str | None = None) -> MRZResult:
    """Parse already extracted MRZ lines. The format is detected automatically."""
    lines = [clean_line(x) for x in lines if clean_line(x)]
    if fmt is None:
        fmt = guess_format(lines)
    if fmt is None:
        raise ValueError(
            f"Cannot detect MRZ format: {len(lines)} lines of length "
            f"{[len(x) for x in lines]}; expected 3x30 (TD1), 2x36 (TD2) or 2x44 (TD3)"
        )
    n, length = FORMATS[fmt]
    if len(lines) != n:
        raise ValueError(f"Format {fmt} requires {n} lines, got {len(lines)}")
    fitted = [_fit(x, length) for x in lines]
    res = _dispatch(fitted, fmt)
    if not res.valid:
        # OCR often miscounts '<' inside the data line, which shifts the tail
        # holding the check digits. Try right-aligning the tail.
        data_idx = 1  # the line with the composite digit is the second in every format
        head = DATA_HEAD[fmt]
        raw = lines[data_idx]
        tail = raw[head:].rstrip("<")
        if tail:
            alt = list(fitted)
            alt[data_idx] = (raw[:head] + tail.rjust(length - head, "<"))[:length]
            alt_res = _dispatch(alt, fmt)
            if alt_res.score > res.score:
                res = alt_res
    return res


# length of the fixed head of the data line, before the filler tail
DATA_HEAD = {"TD1": 18, "TD2": 28, "TD3": 28, "MRVA": 28, "MRVB": 28}
NAME_LINE = {"TD1": 2, "TD2": 0, "TD3": 0, "MRVA": 0, "MRVB": 0}


def _dispatch(lines: list[str], fmt: str) -> MRZResult:
    if fmt == "TD1":
        return parse_td1(*lines)
    if fmt in ("TD3", "MRVA"):
        return parse_td3(*lines, visa=fmt == "MRVA")
    return parse_td2(*lines, visa=fmt == "MRVB")


def merge_results(results: list[MRZResult]) -> MRZResult:
    """Merge several readings of the same MRZ.

    Data lines are protected by check digits, so the best reading wins.
    The name line has no check digits, so it is decided by a per-character
    vote across all readings of the same format.
    """
    best = max(results, key=lambda r: (r.valid, r.score))
    same = [r for r in results if r.format == best.format]
    if len(same) < 3:
        return best
    idx = NAME_LINE[best.format]
    voted = []
    for pos, own in enumerate(best.lines[idx]):
        counts: dict[str, int] = {}
        for r in same:
            c = r.lines[idx][pos]
            counts[c] = counts.get(c, 0) + 1
        top = max(counts.values())
        voted.append(own if counts[own] == top else max(counts, key=counts.get))
    lines = list(best.lines)
    lines[idx] = "".join(voted)
    if lines == best.lines:
        return best
    merged = _dispatch(lines, best.format)
    # keep the fixes of the best reading; name fixes come from the voted line
    merged.corrections = ([c for c in best.corrections if c.field not in NAME_FIELDS]
                          + [c for c in merged.corrections if c.field in NAME_FIELDS])
    return merged


def guess_format(lines: list[str]) -> str | None:
    """Detect the format from the data line: OCR often drops trailing '<'
    from name lines, so their length is not trusted."""
    lens = [len(x) for x in lines]
    if len(lines) == 3 and 27 <= lens[1] <= 33 and max(lens) <= 33 and min(lens) >= 10:
        return "TD1"
    if len(lines) == 2 and lens[0] >= 10 and lens[0] <= lens[1] + 3:
        visa = lines[0][:1] == "V"
        if 40 <= lens[1] <= 48:
            return "MRVA" if visa else "TD3"
        if 33 <= lens[1] <= 39:
            return "MRVB" if visa else "TD2"
    return None


def find_mrz(text_lines: list[str]) -> MRZResult | None:
    """Find an MRZ among arbitrary OCR lines and return the best parse."""
    cand = [clean_line(x) for x in text_lines]
    cand = [x for x in cand if len(x) >= 10 and "<" in x]
    best: MRZResult | None = None
    for size in (3, 2):
        for i in range(len(cand) - size + 1):
            window = cand[i:i + size]
            fmt = guess_format(window)
            if fmt is None:
                continue
            try:
                res = parse_lines(window, fmt)
            except ValueError:
                continue
            if best is None or res.score > best.score:
                best = res
    return best
