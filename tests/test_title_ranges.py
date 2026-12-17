"""2.10: a contents line's LETTERED page range read onto the end of a name is cut off
(a back section listed 'Past Examination Questions ... P.E.1-P.E.76' came out as
'Past Examination Questions P.E.1-P'). Real names that end in a letter or number stay."""
from splitplus.engine.text import clean_title


def test_a_lettered_range_after_the_name_goes():
    assert clean_title("Past Examination Questions P.E.1-P") == "Past Examination Questions"
    assert clean_title("Past Examination Questions P.E.l-P.E.76") == "Past Examination Questions"
    assert clean_title("Appendix A.1-A.12") == "Appendix"


def test_real_names_stay():
    for name in ("Accounting Standard-26", "Part A", "Unit 2", "Admission of a Partner",
                 "Class XII Sample Paper 3", "Section B", "Goods and Services Tax (GST)",
                 # the review's cases: real names ending in lettered abbreviations (2.10 review #7)
                 "Financial Statements of N.P.O. II", "Depreciation as per A.S. 6",
                 "Cash Flow Statement A.S. 3", "Mind Maps M.1"):
        assert clean_title(name) == name, name
