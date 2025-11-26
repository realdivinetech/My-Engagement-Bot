import pytest

from bot.utils.validators import validate_telegram_username


def test_valid_telegram_usernames():
    assert validate_telegram_username('valid_user')
    assert validate_telegram_username('@valid_user')
    assert validate_telegram_username('user12345')


def test_invalid_telegram_usernames():
    assert not validate_telegram_username('usr')  # too short
    assert not validate_telegram_username('this_is_way_too_long_username_over_32_chars')
    assert not validate_telegram_username('bad!name')
    assert not validate_telegram_username('')
