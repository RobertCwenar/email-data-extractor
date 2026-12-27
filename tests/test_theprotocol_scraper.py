from unittest.mock import MagicMock

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from scrapers.scraper_offer_adapter import theprotocol_card_to_record
from scrapers.theprotocol_scraper import TheProtocolScraper


def _mock_playwright(monkeypatch, page):
    playwright_context = MagicMock()
    browser = MagicMock()
    browser_context = MagicMock()
    playwright_context.__enter__.return_value.chromium.launch.return_value = browser
    browser.new_context.return_value = browser_context
    browser_context.new_page.return_value = page
    monkeypatch.setattr(
        "scrapers.theprotocol_scraper.sync_playwright",
        lambda: playwright_context,
    )
    return browser


def test_adapter_extracts_fields_from_card(monkeypatch) -> None:
    link = MagicMock()
    link.get_attribute.return_value = "/szczegoly/praca/analyst,oferta,12345"

    locations = MagicMock()
    locations.all_inner_texts.return_value = ["Wrocław"]

    def locator_side_effect(selector):
        if selector == "[data-test='chip-location']":
            return locations
        return MagicMock()

    link.locator.side_effect = locator_side_effect

    fields = {
        "[data-test='text-jobTitle']": "Data Analyst",
        "[data-test='text-employerName']": "Acme",
        "[data-test='text-workModes']": "Remote",
        "[data-test='text-salary']": "15 000 PLN / month (B2B)",
    }

    monkeypatch.setattr(
        "scrapers.scraper_offer_adapter._text",
        lambda element, selector: fields.get(selector),
    )

    offer = theprotocol_card_to_record(link, "https://theprotocol.it")

    assert offer == {
        "title": "Data Analyst",
        "company": "Acme",
        "location": "Wrocław",
        "contract": None,
        "work_mode": "Remote",
        "salary": "15 000 PLN / month (B2B)",
        "url": "https://theprotocol.it/szczegoly/praca/analyst,oferta,12345",
        "offer_id": "12345",
    }


def test_adapter_returns_none_when_required_data_is_missing(monkeypatch) -> None:
    link = MagicMock()
    link.get_attribute.return_value = "/szczegoly/praca/analyst,oferta,12345"

    fields = {
        "[data-test='text-jobTitle']": "Data Analyst",
        "[data-test='text-employerName']": None,
    }

    monkeypatch.setattr(
        "scrapers.scraper_offer_adapter._text",
        lambda element, selector: fields.get(selector),
    )

    offer = theprotocol_card_to_record(link, "https://theprotocol.it")

    assert offer is None


def test_scraper_returns_no_offers_and_closes_browser_on_http_error(monkeypatch) -> None:
    page = MagicMock()
    browser = _mock_playwright(monkeypatch, page)
    page.goto.return_value.status = 403

    offers = TheProtocolScraper().get_offers_from_page("https://theprotocol.it/praca")

    assert offers == []
    page.wait_for_selector.assert_not_called()
    browser.close.assert_called_once_with()


def test_scraper_returns_empty_when_polish_no_results_message_is_present(monkeypatch) -> None:
    page = MagicMock()
    browser = _mock_playwright(monkeypatch, page)
    page.goto.return_value.status = 200
    cards = MagicMock()
    cards.count.return_value = 0
    page.locator.return_value = cards

    offers = TheProtocolScraper().get_offers_from_page("https://theprotocol.it/praca")

    assert offers == []
    assert "Nie znaleźliśmy oferty, której szukasz" in page.wait_for_function.call_args.kwargs["arg"][1]
    page.evaluate.assert_not_called()
    browser.close.assert_called_once_with()


def test_scraper_logs_timeout_as_unknown_page_state(monkeypatch, caplog) -> None:
    page = MagicMock()
    browser = _mock_playwright(monkeypatch, page)
    page.goto.return_value.status = 200
    page.wait_for_function.side_effect = PlaywrightTimeoutError("timed out")

    offers = TheProtocolScraper().get_offers_from_page("https://theprotocol.it/praca")

    assert offers == []
    assert "timed out waiting for offers or a known empty-results message" in caplog.text
    browser.close.assert_called_once_with()


def test_scraper_scrolls_until_offer_count_is_stable(monkeypatch) -> None:
    page = MagicMock()
    browser = _mock_playwright(monkeypatch, page)
    page.goto.return_value.status = 200
    cards = MagicMock()
    cards.count.side_effect = [1, 1, 1, 2, 2, 2]
    cards.all.return_value = [MagicMock(), MagicMock()]
    page.locator.return_value = cards
    parsed_offers = [
        {"url": "https://theprotocol.it/offer/1"},
        {"url": "https://theprotocol.it/offer/2"},
    ]
    monkeypatch.setattr(
        "scrapers.theprotocol_scraper.theprotocol_card_to_record",
        lambda link, url: parsed_offers.pop(0),
    )

    offers = TheProtocolScraper().get_offers_from_page("https://theprotocol.it/praca")

    assert offers == [
        {"url": "https://theprotocol.it/offer/1"},
        {"url": "https://theprotocol.it/offer/2"},
    ]
    assert page.evaluate.call_count == 5
    browser.close.assert_called_once_with()
