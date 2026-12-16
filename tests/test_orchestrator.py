from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from config import scraper_config
from orchestrator import main
from scrapers.justjoin_scraper import JustJoinScraper
from scrapers.linkedin_scraper import LinkedInScraper
from scrapers.pracuj_scraper import Scraper
from scrapers.rocketjobs_scraper import RocketJobsScraper
from scrapers.theprotocol_scraper import TheProtocolScraper


@pytest.mark.asyncio
async def test_main_runs_real_scraper_classes_with_mocked_page_fetches(
    tmp_path,
    monkeypatch,
):
    urls = {
        "pracuj": "https://pracuj.example/jobs",
        "linkedin": "https://linkedin.example/jobs",
        "rocketjobs": "https://rocketjobs.example/jobs",
        "justjoin": "https://justjoin.example/jobs",
        "theprotocol": "https://theprotocol.example/jobs",
    }

    configured_urls = {
        ("scraper", "urls"): [urls["pracuj"]],
        ("scraper_linkedin", "urls"): [urls["linkedin"]],
        ("scraper_rocketjobs", "urls"): [urls["rocketjobs"]],
        ("scraper_justjoinit", "urls"): [urls["justjoin"]],
        ("scraper_theprotocolit", "urls"): [urls["theprotocol"]],
    }

    monkeypatch.setattr(
        scraper_config,
        "get_list",
        lambda keys: configured_urls.get(tuple(keys), []),
    )

    scraper_files = {
        Scraper: "filter_pracuj_offers.json",
        LinkedInScraper: "filter_linkedin_offers.json",
        RocketJobsScraper: "filter_rocketjobs_offers.json",
        JustJoinScraper: "filter_justjoin_offers.json",
        TheProtocolScraper: "filter_theprotocol_offers.json",
    }

    for scraper_class, filename in scraper_files.items():
        monkeypatch.setattr(
            scraper_class,
            "output_file",
            str(tmp_path / filename),
        )

    scraper_offers = {
        Scraper: [
            {
                "title": "Data Analyst",
                "company": "Example Pracuj",
                "location": "Warszawa",
                "level": "Junior",
                "contract": None,
                "work_mode": None,
                "salary": None,
                "url": "https://pracuj.example/praca/data-analyst,oferta,1001",
            }
        ],
        LinkedInScraper: [
            {
                "title": "Data Engineer",
                "company": "Example LinkedIn",
                "location": "Warszawa",
                "level": None,
                "contract": None,
                "work_mode": "Praca hybrydowa",
                "salary": None,
                "url": "https://www.linkedin.com/jobs/view/2002",
                "offer_id": "2002",
            }
        ],
        RocketJobsScraper: [
            {
                "title": "BI Analyst",
                "company": "Example RocketJobs",
                "location": "Wrocław",
                "level": "Specjalista / Mid",
                "contract": "B2B",
                "work_mode": "Hybrydowo",
                "salary": "12 000 PLN/mies.",
                "url": "https://rocketjobs.example/oferta-pracy/bi-analyst",
            }
        ],
        JustJoinScraper: [
            {
                "title": "Data Operations Analyst",
                "company": "Example JustJoin",
                "location": "Warszawa",
                "level": "Mid",
                "contract": "Permanent",
                "work_mode": "Hybrid",
                "salary": None,
                "url": "https://justjoin.it/job-offer/example-data-operations-analyst-warszawa-data",
                "offer_id": "example-data-operations-analyst-warszawa-data",
            }
        ],
        TheProtocolScraper: [
            {
                "title": "SQL Data Analyst",
                "company": "Example Protocol",
                "location": "Krakow",
                "contract": "B2B",
                "work_mode": "Hybrid",
                "salary": None,
                "url": "https://theprotocol.it/praca/sql-data-analyst%2Coferta%2C12345",
                "offer_id": "12345",
            }
        ],
    }

    mock_offer = MagicMock()
    mock_offer.title = "Python Developer"
    mock_offer.company = "Krzysiumo"
    mock_offer.date = "2026-09-28"

    mock_parser = MagicMock()
    mock_parser.source = "RocketJobs"
    mock_parser.fetch_offers = AsyncMock(return_value=[(mock_offer, "salary text", "cache-1")])

    mock_ai = MagicMock()
    mock_ai.validate_salary_api = AsyncMock(return_value=[])

    mock_db = MagicMock()
    mock_db_insert = MagicMock()
    mock_db_insert.save_offer_with_contracts.side_effect = [101, 102, 103, 104, 105, 106]

    mock_db_query = MagicMock()
    mock_db_query.get_offer_history.return_value = []
    mock_db_query.get_offers_for_status.return_value = []
    mock_db_query.get_salary_history.return_value = []
    mock_db_query.get_job_contract_offer_ids.return_value = []
    mock_db_query.find_same_source_duplicates_batch.return_value = {}

    mock_db_update = MagicMock()

    mock_filter = MagicMock()
    mock_filter.should_save.return_value = True

    fetch_mocks = {}

    with (
        patch("orchestrator.AIService", return_value=mock_ai),
        patch("orchestrator.Database", return_value=mock_db),
        patch("orchestrator.InsertDB", return_value=mock_db_insert),
        patch("orchestrator.QueryDB", return_value=mock_db_query),
        patch("orchestrator.UpdateDB", return_value=mock_db_update),
        patch("orchestrator.FilterService", return_value=mock_filter),
        patch("orchestrator.build_email_parsers", return_value=[mock_parser]),
        patch("orchestrator.Deduplication", return_value=mock_db_query),
    ):
        for scraper_class, offers in scraper_offers.items():
            fetch_mock = patch.object(
                scraper_class,
                "get_offers_from_page",
                return_value=offers,
            ).start()
            fetch_mocks[scraper_class] = fetch_mock

        try:
            await main()
        finally:
            patch.stopall()

    for scraper_class, fetch_mock in fetch_mocks.items():
        fetch_mock.assert_called_once()

    assert mock_filter.should_save.call_count == 6

    assert mock_db_insert.save_offer_with_contracts.call_count == 6

    saved_sources = {call.kwargs["source"] for call in mock_db_insert.save_offer_with_contracts.call_args_list}

    assert len(saved_sources) == 6

    rocketjobs_call = next(
        call for call in mock_db_insert.save_offer_with_contracts.call_args_list if call.args[0].title == "BI Analyst"
    )

    assert rocketjobs_call.kwargs["source"] == "scraper_rocketjobs"

    mock_db_update.normalize_offer_locations.assert_called_once_with()


@pytest.mark.asyncio
async def test_main_retries_once_with_saved_scraper_data_after_failure():
    run_pipeline = AsyncMock(
        side_effect=[
            RuntimeError("temporary AI failure"),
            None,
        ]
    )
    wait = AsyncMock()

    with (
        patch("orchestrator._run_pipeline", run_pipeline),
        patch("orchestrator.asyncio.sleep", wait),
    ):
        await main()

    assert run_pipeline.await_count == 2

    assert run_pipeline.await_args_list[0].kwargs == {"skip_scrapers": False}

    assert run_pipeline.await_args_list[1].kwargs == {"skip_scrapers": True}

    wait.assert_awaited_once_with(90)
