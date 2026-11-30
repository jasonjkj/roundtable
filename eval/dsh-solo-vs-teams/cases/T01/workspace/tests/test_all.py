from parse import parse_ints
from format import format_sum

def test_parse_ints():
    assert parse_ints("a1 b-2 c10") == [1, -2, 10]

def test_format_sum():
    assert format_sum([1, -2, 10]) == "sum=9"