import pytest

from app.adapters.http import split_array


def test_records_keep_their_exact_text() -> None:
    first = '{ "b":1.50,\n "a" : "\\u0627, ] }" }'

    assert split_array(f" [ {first} ,[1, 2]\n] \n") == [first, "[1, 2]"]
    assert split_array("[]") == []


@pytest.mark.parametrize("body", ["", "{}", "[", "[1", "[1 2]", "[1,]", "[1] x", "<html>"])
def test_malformed_response_is_an_error(body: str) -> None:
    with pytest.raises(ValueError, match=r".+"):
        split_array(body)
