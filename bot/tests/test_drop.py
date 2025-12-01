import pytest
from bot.utils.validators import validate_twitter_link


@pytest.mark.parametrize(
    "link,expected",
    [
        ("https://twitter.com/user/status/1234567890", True),
        ("https://x.com/user/status/1234567890", True),
        ("twitter.com/user/status/1234567890", True),
        ("x.com/user/status/1234567890", True),
        ("https://www.twitter.com/user/status/1234567890", True),
        ("https://www.x.com/user/status/1234567890", True),
        ("www.twitter.com/user/status/1234567890", True),
        ("www.x.com/user/status/1234567890", True),
        ("https://twitter.com/user", False),
        ("https://x.com/user", False),
        ("not a link", False),
        ("https://google.com", False),
    ],
)
def test_validate_twitter_link(link, expected):
    assert validate_twitter_link(link) is expected
