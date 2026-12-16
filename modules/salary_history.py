import logging
from datetime import datetime
from typing import Any

from database.queries import QueryDB
from modules.statistics_salary import SalaryStatistics
from offer import SalaryHistoryRecord, SalaryStatisticsOffer

logger = logging.getLogger(__name__)


class SalaryHistory:
    def __init__(self, db_read: QueryDB) -> None:
        self.db_read = db_read
        self.statistics: dict[
            tuple[str | None, str | None],
            SalaryStatisticsOffer,
        ] = {}
        self.salary_statistics = SalaryStatistics()
        self.history: list[SalaryHistoryRecord] = []
        self._history_by_job: dict[
            tuple[str, str],
            list[tuple[datetime, SalaryHistoryRecord]],
        ] = {}

    def process_history(self) -> None:
        history_data = self.db_read.get_salary_history()
        self.history = self.get_history(history_data)
        self._history_by_job = {}

        for offer in self.history:
            if not offer.company or not offer.title or not offer.date:
                continue

            try:
                offer_date = datetime.fromisoformat(offer.date)
            except (ValueError, TypeError):
                logger.warning("Invalid salary history date for offer %s", offer.id)
                continue

            key = (offer.company, offer.title)
            self._history_by_job.setdefault(key, []).append((offer_date, offer))
        groups = self.group_history(self.history)
        self.statistics = {}

        for key, data in groups.items():
            statistics = self.calculate_statistics(data)

            if statistics is None:
                continue

            self.statistics[key] = statistics

    def _to_float(self, value: Any) -> float | None:
        try:
            return float(value) if value not in (None, "") else None
        except (ValueError, TypeError):
            return None

    def get_history(self, history_data: list[tuple[Any, ...]]) -> list[SalaryHistoryRecord]:
        history = []

        for offer in history_data:
            salary_min = self._to_float(offer[3])
            salary_max = self._to_float(offer[4])

            history.append(
                SalaryHistoryRecord(
                    id=offer[0],
                    title=offer[1],
                    company=offer[2],
                    salary_min=salary_min,
                    salary_max=salary_max,
                    date=offer[5],
                    category=offer[6],
                    level=offer[7],
                )
            )

        return history

    def calculate_statistics(
        self,
        history: list[tuple[float | None, float | None]],
    ) -> SalaryStatisticsOffer | None:
        if not history:
            return None

        salary_min = [minimum for minimum, maximum in history if minimum is not None]

        salary_max = [maximum for minimum, maximum in history if maximum is not None]

        average_min = self.salary_statistics.average_salary(salary_min)
        average_max = self.salary_statistics.average_salary(salary_max)
        median_min = self.salary_statistics.median_salary(salary_min)
        median_max = self.salary_statistics.median_salary(salary_max)
        standard_deviation_min = self.salary_statistics.standard_deviation(salary_min)
        standard_deviation_max = self.salary_statistics.standard_deviation(salary_max)

        return SalaryStatisticsOffer(
            count_min=len(salary_min),
            count_max=len(salary_max),
            avg_min=average_min,
            avg_max=average_max,
            median_min=median_min,
            median_max=median_max,
            std_dev_min=standard_deviation_min,
            std_dev_max=standard_deviation_max,
        )

    def group_history(
        self, history: list[SalaryHistoryRecord]
    ) -> dict[
        tuple[str | None, str | None],
        list[tuple[float | None, float | None]],
    ]:
        groups: dict[tuple[str | None, str | None], list[tuple[float | None, float | None]]] = {}

        for offer in history:
            key = (offer.category, offer.level)

            if key not in groups:
                groups[key] = []

            groups[key].append((offer.salary_min, offer.salary_max))

        return groups

    def get_salary(self, category: str, level: str) -> tuple[float | None, float | None] | None:
        key = (category, level)

        logger.debug(f"Looking for salary history:, {key}")

        statistics = self.statistics.get((category, level))

        if not statistics:
            return None

        return (
            statistics.median_min,
            statistics.median_max,
        )

    def find_real_salary(
        self, company: str, title: str, date: str, months: int = 2
    ) -> tuple[float | None, float | None] | None:
        if not company or not title or not date:
            return None

        try:
            target_date = datetime.fromisoformat(date)
        except (ValueError, TypeError):
            return None

        key = (company, title)
        matches = []

        for offer_date, offer in self._history_by_job.get(key, []):
            if offer_date == target_date:
                continue

            if offer.salary_min is None and offer.salary_max is None:
                continue

            difference = abs((target_date - offer_date).days)

            if difference <= months * 30:
                matches.append((difference, offer))

        if not matches:
            return None

        closest_offer = min(matches, key=lambda item: item[0])[1]

        return (
            closest_offer.salary_min,
            closest_offer.salary_max,
        )
