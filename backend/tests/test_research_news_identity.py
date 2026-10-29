from app.engines.research.corp_action import headline_matches_company


def test_news_search_hit_requires_company_identity():
    assert headline_matches_company("DEE Development Engineers fixes record date", "DEE Development Engineers Limited", "DEEDEV")
    assert headline_matches_company("DEEDEV reports quarterly results", "DEE Development Engineers Limited", "DEEDEV")
    assert not headline_matches_company("VISHAL NIRMITI LTD. Stock/Share price", "DEE Development Engineers Limited", "DEEDEV")
    assert not headline_matches_company("IOC Olympic committee announces meeting", "Indian Oil Corporation Limited", "IOC")
    assert not headline_matches_company("IOC Olympic committee announces meeting", "IOC", "IOC")
    assert headline_matches_company("Indian Oil Corporation announces results", "Indian Oil Corporation Limited", "IOC")
