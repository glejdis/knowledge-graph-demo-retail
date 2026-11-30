"""Guards for the synthetic documents: they describe one incident and must not drift apart."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from bootstrap.agent.evaluate import load_questions, normalize
from bootstrap.settings import DOCUMENTS_DIR

DELIVERY_TO_STORE = {
    "DL-26-11-4412": "ST-HH-014",
    "DL-26-11-4413": "ST-LU-007",
    "DL-26-11-4414": "ST-KI-003",
    "DL-26-11-4420": "ST-HB-005",
    "DL-26-11-4421": "ST-HB-009",
}
THRESHOLD_CELSIUS = -15.0


def read(relative: str) -> str:
    return (DOCUMENTS_DIR / relative).read_text(encoding="utf-8")


def all_documents() -> list[Path]:
    return sorted(DOCUMENTS_DIR.rglob("*.md"))


def logger_readings(text: str) -> list[tuple[int, float]]:
    """(minute of day, air temperature) for each row of a logger table."""
    rows = re.findall(r"^\|\s*(\d{2}):(\d{2})\s*\|\s*(-?\d+\.\d) °C\s*\|", text, flags=re.MULTILINE)
    return [(int(hour) * 60 + int(minute), float(celsius)) for hour, minute, celsius in rows]


def crossings(readings: list[tuple[int, float]], threshold: float) -> tuple[float, float]:
    """Minutes of the rising and the falling crossing of `threshold`, by linear interpolation."""
    rising = falling = None
    for (t0, c0), (t1, c1) in zip(readings, readings[1:], strict=False):
        at = t0 + (threshold - c0) / (c1 - c0) * (t1 - t0) if c0 != c1 else None
        if c0 < threshold <= c1 and rising is None:
            rising = at
        if c0 >= threshold > c1:
            falling = at
    assert rising is not None
    assert falling is not None
    return rising, falling


def clock(value: str) -> int:
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def test_every_document_is_marked_as_synthetic() -> None:
    documents = all_documents()

    assert documents
    for path in documents:
        assert "Synthetic demo document" in path.read_text(encoding="utf-8"), path.name


def test_evaluation_evidence_points_at_existing_documents() -> None:
    for question in load_questions():
        for relative in question["evidence"]:
            assert (DOCUMENTS_DIR / relative).is_file(), relative


def test_expected_terms_can_be_found_in_the_evidence_documents() -> None:
    """A question must be answerable from the documents it names, so a typo cannot make it fail for good."""
    for question in load_questions():
        evidence = normalize("\n".join(read(relative) for relative in question["evidence"]))
        for term in question["must_mention"]:
            assert any(normalize(option) in evidence for option in term.split("|")), (question["id"], term)


@pytest.mark.parametrize(("delivery", "store"), DELIVERY_TO_STORE.items())
def test_each_delivery_is_traceable_from_tour_to_receiving_to_batch(delivery: str, store: str) -> None:
    tours = read("logistics/tour-sheet-T-1117-03.md") + read("logistics/tour-sheet-T-1117-05.md")
    receiving = "".join(path.read_text(encoding="utf-8") for path in (DOCUMENTS_DIR / "receiving").glob("*.md"))
    master = read("directory/store-master-data.md")

    assert re.search(rf"{delivery} \| .*\({store}\)", tours), "tour sheet row"
    assert delivery in receiving
    assert store in master
    if delivery != "DL-26-11-4412":
        assert delivery in read("quality/batch-record-LOT-26-1103-B.md")


@pytest.mark.parametrize(
    ("logger", "threshold", "statement"),
    [
        (
            "cold-chain/logger-report-RF22-2026-11-17.md",
            -15.0,
            r"Time above -15 °C: (\d\d:\d\d) to (\d\d:\d\d), in total (\d+) h (\d+) min",
        ),
        (
            "cold-chain/logger-report-RF22-2026-11-17.md",
            -10.0,
            r"Time above -10 °C: (\d\d:\d\d) to (\d\d:\d\d), in total (\d+) h (\d+) min",
        ),
    ],
)
def test_logger_summary_matches_the_readings(logger: str, threshold: float, statement: str) -> None:
    text = read(logger)
    start, end, hours, minutes = re.search(statement, text).groups()  # type: ignore[union-attr]

    rising, falling = crossings(logger_readings(text), threshold)

    assert abs(rising - clock(start)) <= 1
    assert abs(falling - clock(end)) <= 1
    assert abs((falling - rising) - (int(hours) * 60 + int(minutes))) <= 1


def test_logger_peak_matches_the_summary() -> None:
    text = read("cold-chain/logger-report-RF22-2026-11-17.md")
    readings = logger_readings(text)

    peak_minute, peak = max(readings, key=lambda reading: reading[1])

    assert peak == -5.8
    assert f"{peak_minute // 60:02d}:{peak_minute % 60:02d}" == "10:18"
    assert "Peak: -5.8 °C at 10:18" in text


def test_control_tour_never_leaves_the_allowed_range() -> None:
    readings = logger_readings(read("cold-chain/logger-report-RF31-2026-11-17.md"))

    assert max(celsius for _, celsius in readings) <= THRESHOLD_CELSIUS


def test_receiving_records_tell_the_intended_story() -> None:
    def core_temperatures(relative: str) -> list[float]:
        rows = re.findall(r"Core temperature, \w+ carton \| (-?\d+\.\d) °C", read(relative))
        return [float(value) for value in rows]

    luebeck = core_temperatures("receiving/goods-receipt-luebeck-altstadt-2026-11-17.md")
    hamburg = core_temperatures("receiving/goods-receipt-hamburg-eppendorf-2026-11-17.md")

    assert len(luebeck) == len(hamburg) == 3
    assert all(value > THRESHOLD_CELSIUS for value in luebeck)
    assert all(value <= THRESHOLD_CELSIUS for value in hamburg)
    assert "not measured" in read("receiving/goods-receipt-kiel-holtenau-2026-11-17.md")


def test_carrier_report_and_logger_agree_on_the_failure_times() -> None:
    logger = read("cold-chain/logger-report-RF22-2026-11-17.md")
    carrier = read("cold-chain/carrier-incident-report-INC-26-1117-RF22.md")

    assert "07:05" in logger
    assert "Alarm A-17" in carrier
    assert re.search(r"07:05 \| Alarm A-17", carrier)
    assert "10:40" in logger and re.search(r"10:40 \| Unit RF-22 restarted", carrier)


def test_procedure_and_work_instruction_use_the_same_threshold() -> None:
    assert "-15 °C" in read("procedures/SOP-QM-014-frozen-goods-temperature-deviation.md")
    assert "-15 °C" in read("procedures/WI-LOG-007-frozen-goods-receiving.md")
