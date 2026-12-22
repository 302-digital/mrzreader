import pytest

from app.mrz.parser import check_digit, find_mrz, parse_lines

# Specimens from ICAO Doc 9303
TD3 = ["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
       "L898902C36UTO7408122F1204159ZE184226B<<<<<10"]
TD2 = ["I<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<",
       "D231458907UTO7408122F1204159<<<<<<<6"]
TD1 = ["I<UTOD231458907<<<<<<<<<<<<<<<",
       "7408122F1204159UTO<<<<<<<<<<<6",
       "ERIKSSON<<ANNA<MARIA<<<<<<<<<<"]
MRVA = ["V<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
        "L8988901C4XXX4009078F96121096ZE184226B<<<<<<"]
MRVB = ["V<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<",
        "L8988901C4XXX4009078F9612109<<<<<<<<"]


def test_check_digit():
    assert check_digit("L898902C3") == "6"
    assert check_digit("740812") == "2"
    assert check_digit("<<<<<") == "0"


def test_td3():
    r = parse_lines(TD3)
    assert r.format == "TD3" and r.valid
    f = r.fields
    assert f["surname"] == "ERIKSSON"
    assert f["given_names"] == "ANNA MARIA"
    assert f["document_number"] == "L898902C3"
    assert f["birth_date"] == "1974-08-12"
    assert f["expiry_date"] == "2012-04-15"
    assert f["sex"] == "F"
    assert f["personal_number"] == "ZE184226B"
    assert f["issuing_country"] == "UTO" and f["nationality"] == "UTO"


def test_td2():
    r = parse_lines(TD2)
    assert r.format == "TD2" and r.valid
    assert r.fields["document_number"] == "D23145890"


def test_td1():
    r = parse_lines(TD1)
    assert r.format == "TD1" and r.valid, r.checks
    assert r.fields["document_number"] == "D23145890"
    assert r.fields["surname"] == "ERIKSSON"


def test_td1_long_document_number():
    # ICAO 9303-5: a number longer than 9 chars continues in optional data
    l1 = "I<UTOD23145890<7349<<<<<<<<<<<"
    l2 = "3407127M9507122UTO<<<<<<<<<<<"
    l2 += check_digit(l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29])
    r = parse_lines([l1, l2, "STEVENSON<<PETER<JOHN<<<<<<<<<"])
    assert r.fields["document_number"] == "D23145890734"
    assert r.checks["document_number"]
    assert r.valid, r.checks


@pytest.mark.parametrize("lines,fmt", [(MRVA, "MRVA"), (MRVB, "MRVB")])
def test_visas(lines, fmt):
    r = parse_lines(lines)
    assert r.format == fmt and r.valid, r.checks
    assert r.fields["document_number"] == "L8988901C"
    assert r.fields["birth_date"] == "1940-09-07"


def test_ocr_confusions_are_corrected():
    # O instead of 0 in the number and date, 'K' instead of '<'
    l2 = "L8989O2C36UTO74O8122F1204159ZE184226B<<<<<10"
    r = parse_lines([TD3[0], l2])
    assert r.valid, r.checks
    assert r.fields["document_number"] == "L898902C3"
    assert r.fields["birth_date"] == "1974-08-12"
    assert r.corrections and r.corrections[0].field == "document_number"


def test_invalid_check_digit_detected():
    l2 = TD3[1][:19] + "9" + TD3[1][20:]
    r = parse_lines([TD3[0], l2])
    assert not r.valid
    assert r.checks["birth_date"] is False


def test_find_mrz_in_noisy_text():
    text = ["PASSPORT", "some noise 12345", "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
            "L898902C36UTO7408122F1204159ZE184226B<<<<<10", "<"]
    r = find_mrz(text)
    assert r is not None and r.valid


def test_unknown_format():
    with pytest.raises(ValueError):
        parse_lines(["ABC<<", "DEF<<"])


def test_noise_after_name_fillers_is_dropped():
    l1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<K66K<<"
    r = parse_lines([l1, TD3[1]])
    assert r.fields["surname"] == "ERIKSSON"
    assert r.fields["given_names"] == "ANNA MARIA"


def test_surname_only():
    r = parse_lines(["P<UTOERIKSSON<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<", TD3[1]])
    assert r.fields["surname"] == "ERIKSSON" and r.fields["given_names"] == ""


def name_fixes(r):
    return [(c.field, c.original, c.corrected) for c in r.corrections]


@pytest.mark.parametrize("tail", ["K" * 19, "KKCKGKKKKCKKKKKKKKK", "<KKKKKKKKKKKKKKKKKK"])
def test_filler_tail_read_as_letters(tail):
    # no '<<<' is left at all: the whole filler tail came out as K, C or G
    r = parse_lines(["P<UTOERIKSSON<<ANNA<MARIA" + tail, TD3[1]])
    assert r.fields["surname"] == "ERIKSSON"
    assert r.fields["given_names"] == "ANNA MARIA"
    assert r.valid                      # the name line has no check digit
    assert len(r.corrections) == 1
    assert r.corrections[0].field == "given_names"
    assert r.corrections[0].corrected == "ANNA MARIA"


@pytest.mark.parametrize("letter", ["K", "C", "G"])
def test_single_filler_read_as_letter(letter):
    r = parse_lines([f"P<UTOERIKSSON<<ANNA<MARIA<{letter}<<<<<<<<<<<<<<<<<", TD3[1]])
    assert r.fields["given_names"] == "ANNA MARIA"
    assert name_fixes(r) == [("given_names", f"ANNA MARIA {letter}", "ANNA MARIA")]


def test_single_letter_then_misread_tail():
    r = parse_lines(["P<UTOERIKSSON<<ANNA<MARIA<K<KKKKKKKKKKKKKKKKK", TD3[1]])
    assert r.fields["given_names"] == "ANNA MARIA"
    assert [c.field for c in r.corrections] == ["given_names"]


def test_filler_noise_in_surname_only_name():
    r = parse_lines(["P<UTOERIKSSON" + "K" * 31, TD3[1]])
    assert r.fields["surname"] == "ERIKSSON" and r.fields["given_names"] == ""
    assert [c.field for c in r.corrections] == ["surname"]


def test_filler_noise_in_td1_and_td2():
    r = parse_lines([TD1[0], TD1[1], "ERIKSSON<<ANNA<MARIA<K<<<<<<<<"])
    assert r.fields["given_names"] == "ANNA MARIA" and len(r.corrections) == 1
    r = parse_lines(["I<UTOERIKSSON<<ANNA<MARIAKKKKKKKKKKK", TD2[1]])
    assert r.fields["given_names"] == "ANNA MARIA" and len(r.corrections) == 1


@pytest.mark.parametrize("l1", [
    TD3[0],
    "P<UTOERIKSSON<<ANNA<MARIK<<<<<<<<<<<<<<<<<<<",     # the name itself ends in K
    "P<UTOBECK<<ERIC<<<<<<<<<<<<<<<<<<<<<<<<<<<<<",
    "P<UTOERIKSSON<<K<<<<<<<<<<<<<<<<<<<<<<<<<<<<",     # the only given name is one letter
    "P<UTOERIKSSON<<ANNA<MARIA<JK<<<<<<<<<<<<<<<<",
    "P<UTOERIKSSON<<ANNA<MARIA<B<<<<<<<<<<<<<<<<<",     # not a letter fillers turn into
    "P<UTO" + "A" * 20 + "<<" + "B" * 15 + "<K",        # no filler follows: a full field
])
def test_real_names_are_not_touched(l1):
    r = parse_lines([l1, TD3[1]])
    assert r.corrections == []
    surname, _, given = l1[5:].rstrip("<").partition("<<")
    assert r.fields["surname"] == surname.replace("<", " ")
    assert r.fields["given_names"] == given.replace("<", " ")
