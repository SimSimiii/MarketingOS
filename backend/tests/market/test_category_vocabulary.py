"""Shared category vocabulary is words a company could be told apart by."""

from app.market.claims import significant_words


def test_filler_words_never_count_as_category_language():
    words = significant_words(
        "Proposals like these are required via the full CRM, available on average per deal"
    )
    assert words == {"proposals", "crm", "deal"}


def test_a_competitor_that_could_not_be_read_is_named_in_the_summary():
    from app.market.claims import Claim, ClaimAxis, ClaimSet
    from app.market.positioning import build
    from app.market.rivals import RivalProfile

    def claim(text: str) -> Claim:
        return Claim(text=text, verbatim=text, axis=ClaimAxis.SPEED)

    read = RivalProfile(name="Qwilr", url="https://qwilr.example", verified=True,
                        claims=ClaimSet(claims=[claim("Proposals in minutes")]))
    leader = RivalProfile(name="PandaDoc", url="https://pandadoc.example")
    result = build(ClaimSet(claims=[claim("Proposals in 17 minutes")]), [read, leader])

    assert result.rivals_unread == ["PandaDoc"]
    assert result.summary().startswith(
        "1 competitor(s) read (1 could not be read and are missing from this comparison: PandaDoc) - "
    )
    assert "could not be read" not in build(ClaimSet(claims=[claim("Fast")]), [read]).summary()
