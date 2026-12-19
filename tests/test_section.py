import io
import os

import pytest

from mepcoord import section

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "samples", "typical_section.csv")


def parse(text):
    import csv
    return section.parse_rows(list(csv.DictReader(io.StringIO(text))))


HEADER = "id,name,kind,system,type,width,height,offset,elevation,slope,priority\n"


def test_sample_loads_and_is_clean():
    svcs = section.load_csv(SAMPLE)
    assert [s.id for s in svcs] == ["SA", "RA", "LV", "ELV", "FA", "CHWF", "CHWR", "SPR", "DRN"]
    assert section.validate(svcs, 2400) == []


def test_centres_for_rect_and_round():
    svcs = section.load_csv(SAMPLE)
    sa = svcs[0]
    assert (sa.center_offset, sa.center_elevation) == (550, 3750)
    chw = svcs[5]
    assert (chw.center_offset, chw.center_elevation) == (1250, 3350)
    assert svcs[-1].slope == pytest.approx(0.01)


@pytest.mark.parametrize("text,value", [("1:100", 0.01), ("1%", 0.01), ("0.02", 0.02), ("", 0.0)])
def test_parse_slope(text, value):
    assert section.parse_slope(text) == pytest.approx(value)


def test_overlap_and_outside_are_errors():
    svcs = parse(HEADER +
                 "A,a,duct,,,900,400,100,3550,,2\n"
                 "B,b,duct,,,600,300,800,3600,,2\n"
                 "C,c,pipe,,,100,,2390,3000,,3\n")
    msgs = [i.message for i in section.validate(svcs, 2400) if i.level == "error"]
    assert any("A and B overlap" in m for m in msgs)
    assert any("C sits outside" in m for m in msgs)


def test_tight_clearance_is_warning():
    svcs = parse(HEADER +
                 "A,a,duct,,,500,300,100,3500,,2\n"
                 "B,b,duct,,,500,300,610,3500,,2\n")
    issues = section.validate(svcs, 2400)
    assert [i.level for i in issues] == ["warning"]


@pytest.mark.parametrize("row,msg", [
    ("A,a,box,,,500,300,100,3500,,2", "kind must be"),
    ("A,a,duct,,,500,,100,3500,,2", "'height' is required"),
    ("A,a,pipe,,,abc,,100,3500,,2", "not a number"),
])
def test_bad_rows(row, msg):
    with pytest.raises(section.SectionError) as e:
        parse(HEADER + row + "\n")
    assert msg in str(e.value)


def test_duplicate_id():
    with pytest.raises(section.SectionError):
        parse(HEADER + "A,a,pipe,,,100,,100,3500,,2\nA,b,pipe,,,100,,300,3500,,2\n")
