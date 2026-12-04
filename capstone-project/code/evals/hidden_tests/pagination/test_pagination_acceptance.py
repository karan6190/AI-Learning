import pytest

from app.users import list_users


def test_first_page():
    assert len(list_users(page=1, limit=3)) == 3


def test_pages_do_not_overlap():
    a = {u.email for u in list_users(page=1, limit=3)}
    b = {u.email for u in list_users(page=2, limit=3)}
    assert a and b and not (a & b)


def test_page_past_the_end_is_empty():
    assert list_users(page=99, limit=10) == []


def test_limit_over_100_rejected():
    with pytest.raises(ValueError):
        list_users(page=1, limit=101)


def test_default_still_works():
    assert len(list_users()) >= 7
