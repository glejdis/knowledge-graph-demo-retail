from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from bootstrap.settings import ONTOLOGY_FILE, Settings
from graph_explorer import __main__ as cli
from graph_explorer.source import GraphUnavailable, graph_index_name, read_snapshot

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "run_graph_explorer.py"

ONTOLOGY = ONTOLOGY_FILE.read_text(encoding="utf-8")


def knowledge_source(**extra: Any) -> dict[str, Any]:
    parameters = {
        "createdResources": {"index": "incident-graph-index", "graphIndex": "incident-graph-graph-index"},
        **extra,
    }
    return {"name": "incident-graph", "azureBlobParameters": parameters}


class FakeSearch:
    """Stands in for SearchAdminClient and remembers what was asked."""

    def __init__(self, source: dict[str, Any] | None, indexes: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.source = source
        self.indexes = indexes or {}
        self.index_requests: list[tuple[str, str | None]] = []
        self.gql: list[tuple[str, str]] = []

    def get_knowledge_source(self, name: str) -> dict[str, Any] | None:
        return self.source

    def search_index(self, index: str, *, select: str | None = None, top: int = 1000) -> dict[str, Any]:
        self.index_requests.append((index, select))
        rows = self.indexes[index]
        return {"value": rows, "@odata.count": len(rows)}

    def query_graph(self, index: str, gql: str) -> dict[str, Any]:
        self.gql.append((index, gql))
        return {
            "value": [{"delivery": "DL-26-11-4413", "event": "INC-26-1117-RF22"}],
            "@search.graphStats": {"totalMs": 39},
        }


TRIPLE = {
    "edge_hash": "h1",
    "subject": "DL-1",
    "subject_type": "Delivery",
    "subject_id": "s1",
    "subject_id_display_name": "DL-1",
    "predicate": "deliveredTo",
    "object": "Kiel",
    "object_type": "Store",
    "object_id": "o1",
    "object_id_display_name": "Kiel",
    "chunk_id": "c1",
}
CHUNK = {
    "uid": "c1",
    "blob_url": "https://x.blob.core.windows.net/knowledge/logistics/tour-sheet.md",
    "snippet": "Kiel",
}


def fake_with_graph(**extra: Any) -> FakeSearch:
    return FakeSearch(
        knowledge_source(**extra), {"incident-graph-graph-index": [TRIPLE], "incident-graph-index": [CHUNK]}
    )


# --- reading the service ------------------------------------------------------------------------------------------


def test_the_snapshot_reads_the_graph_index_and_the_chunk_index_that_the_source_created(settings: Settings) -> None:
    fake = fake_with_graph()

    snapshot = read_snapshot(fake, settings)  # type: ignore[arg-type]

    assert snapshot.graph_index == "incident-graph-graph-index"
    assert snapshot.triples == [TRIPLE]
    assert snapshot.chunks == [CHUNK]
    assert fake.index_requests == [
        ("incident-graph-graph-index", "*"),
        ("incident-graph-index", "uid,blob_url,snippet"),
    ]


def test_the_ontology_comes_from_the_source_and_falls_back_to_the_local_file(settings: Settings) -> None:
    deployed = '{"@graph": []}'
    with_inline = fake_with_graph(graphExtraction={"ontology": {"kind": "inline", "value": deployed}})

    assert read_snapshot(with_inline, settings).ontology == deployed  # type: ignore[arg-type]
    assert read_snapshot(fake_with_graph(), settings).ontology == ONTOLOGY  # type: ignore[arg-type]


def test_a_missing_graph_source_says_how_to_create_it(settings: Settings) -> None:
    with pytest.raises(GraphUnavailable, match="ENABLE_ENTITY_GRAPH"):
        read_snapshot(FakeSearch(None), settings)  # type: ignore[arg-type]


def test_a_source_without_a_graph_index_says_that_ingestion_may_still_run() -> None:
    with pytest.raises(GraphUnavailable, match="no graph index yet"):
        graph_index_name({"name": "incident-graph", "azureBlobParameters": {}})


def test_a_graph_that_is_too_large_to_draw_points_to_the_gql_command(settings: Settings) -> None:
    class Truncated(FakeSearch):
        def search_index(self, index: str, *, select: str | None = None, top: int = 1000) -> dict[str, Any]:
            return {"value": [TRIPLE], "@odata.count": 5000}

    with pytest.raises(GraphUnavailable, match="gql"):
        read_snapshot(Truncated(knowledge_source()), settings)  # type: ignore[arg-type]


# --- the commands -------------------------------------------------------------------------------------------------


def test_view_writes_one_page_with_the_graph_and_opens_it_on_request(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    output = tmp_path / "nested" / "graph.html"
    fake = fake_with_graph(graphExtraction={"ontology": {"kind": "inline", "value": ONTOLOGY}})

    cli.run_view(fake, settings, output, open_page=False)  # type: ignore[arg-type]
    assert opened == []

    cli.run_view(fake, settings, output, open_page=True)  # type: ignore[arg-type]
    assert opened == [output.resolve().as_uri()]
    page = output.read_text(encoding="utf-8")
    assert "incident-graph-graph-index" in page
    assert "deliveredTo" in page


def test_gql_prints_the_rows_and_how_long_the_query_took(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = fake_with_graph()
    query = "MATCH (d:Delivery)-[x]->(e:TemperatureEvent) RETURN d.name AS delivery, e.name AS event"

    cli.run_gql(fake, settings, query)  # type: ignore[arg-type]

    assert fake.gql == [("incident-graph-graph-index", query)]
    printed = capsys.readouterr().out
    assert "DL-26-11-4413  INC-26-1117-RF22" in printed
    assert "1 row in 39 ms" in printed


def test_a_table_aligns_the_columns_and_writes_other_values_as_json() -> None:
    table = cli.format_table([{"store": "Kiel", "count": 2}, {"store": "Lübeck-Altstadt", "count": None}])

    assert table.splitlines() == [
        "store            count",
        "---------------  -----",
        "Kiel             2",
        "Lübeck-Altstadt  null",
    ]
    assert cli.format_table([]) == "No rows."
    assert cli.format_cell({"a": 1}) == '{"a": 1}'


def test_view_is_the_default_command() -> None:
    assert cli.parse_args([]).command == "view"
    assert cli.parse_args(["--no-open"]).no_open is True
    assert cli.parse_args(["gql", "MATCH (n) RETURN n"]).query == "MATCH (n) RETURN n"
    with pytest.raises(SystemExit):
        cli.parse_args(["gql"])


# --- the launcher -------------------------------------------------------------------------------------------------


def load_launcher(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(HOOK.parent))  # the launcher imports run_bootstrap from its own folder
    spec = importlib.util.spec_from_file_location("run_graph_explorer", HOOK)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_launcher_runs_the_module_from_src_with_the_azd_values(monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = load_launcher(monkeypatch)
    calls: list[dict[str, Any]] = []

    def fake_run(command: list[str], **kwargs: Any) -> Any:
        calls.append({"command": command, **kwargs})
        return type("Done", (), {"returncode": 0})()

    monkeypatch.setattr(launcher, "ensure_environment", lambda: Path("venv-python"))
    monkeypatch.setattr(launcher, "azd_values", lambda: {"AZURE_SEARCH_ENDPOINT": "https://srch.example"})
    monkeypatch.setattr(launcher.subprocess, "run", fake_run)
    monkeypatch.setattr(launcher.sys, "argv", ["run_graph_explorer.py", "gql", "MATCH (n) RETURN n"])

    assert launcher.main() == 0
    call = calls[0]
    assert call["command"] == ["venv-python", "-m", "graph_explorer", "gql", "MATCH (n) RETURN n"]
    assert call["cwd"] == launcher.DEMO_DIR / "src"
    assert call["env"]["AZURE_SEARCH_ENDPOINT"] == "https://srch.example"
