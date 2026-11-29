"""Look at the entity graph that Foundry IQ extracted from the documents. Both commands only read.

    python -m graph_explorer                    # draw the graph in a web page and open it
    python -m graph_explorer view --no-open     # write the page without opening it
    python -m graph_explorer gql "MATCH ..."    # run a GQL query against the graph and print the rows

Start it through hooks/run_graph_explorer.py, which sets up the virtual environment and the azd values.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from azure.identity import DefaultAzureCredential

from bootstrap.search_api import SearchAdminClient, SearchApiError
from bootstrap.settings import DEMO_DIR, Settings, SettingsError

from .graph import build_graph
from .ontology import read_ontology
from .page import render_page
from .source import GraphUnavailable, get_graph_source, graph_index_name, read_snapshot

log = logging.getLogger("graph_explorer")

DEFAULT_PAGE = DEMO_DIR / ".azure" / "entity-graph.html"  # inside the git-ignored azd folder


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m graph_explorer", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command")

    view = commands.add_parser("view", help="draw the graph in a web page (default)")
    view.add_argument(
        "--output", type=Path, default=DEFAULT_PAGE, help=f"where to write the page (default: {DEFAULT_PAGE})"
    )
    view.add_argument("--no-open", action="store_true", help="write the page without opening it")

    gql = commands.add_parser("gql", help="run a GQL query against the graph")
    gql.add_argument("query", help='for example "MATCH (d:Delivery) RETURN d.name AS delivery"')
    return parser


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse the command line; `view` is the default command, so options may follow the module name directly."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments or (arguments[0].startswith("-") and arguments[0] not in ("-h", "--help")):
        arguments.insert(0, "view")
    return build_parser().parse_args(arguments)


def run_view(client: SearchAdminClient, settings: Settings, output: Path, *, open_page: bool) -> None:
    snapshot = read_snapshot(client, settings)
    graph = build_graph(snapshot.triples, snapshot.chunks)
    payload = {
        "graph": graph,
        "ontology": read_ontology(snapshot.ontology),
        "source": {"graphIndex": snapshot.graph_index},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_page(payload), encoding="utf-8")
    log.info(
        "%d entities and %d relationships, stated in %d passages",
        len(graph["nodes"]),
        len(graph["edges"]),
        len(graph["passages"]),
    )
    log.info("Wrote %s", output)
    if open_page:
        webbrowser.open(output.resolve().as_uri())


def format_cell(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def format_table(rows: list[dict[str, Any]]) -> str:
    """Left-aligned columns, in the order in which the query returned them."""
    if not rows:
        return "No rows."
    columns = list(rows[0])
    lines = [[format_cell(row.get(column)) for column in columns] for row in rows]
    widths = [max(len(column), *(len(line[index]) for line in lines)) for index, column in enumerate(columns)]

    def render(cells: Sequence[str]) -> str:
        return "  ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True)).rstrip()

    return "\n".join([render(columns), render(["-" * width for width in widths]), *(render(line) for line in lines)])


def run_gql(client: SearchAdminClient, settings: Settings, query: str) -> None:
    result = client.query_graph(graph_index_name(get_graph_source(client, settings)), query)
    rows = result.get("value", [])
    print(format_table(rows))
    took = result.get("@search.graphStats", {}).get("totalMs")
    print(f"\n{len(rows)} {'row' if len(rows) == 1 else 'rows'}" + (f" in {took} ms" if took is not None else ""))


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # entity names contain characters that a Windows console may lack
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    logging.getLogger("azure").setLevel(logging.WARNING)

    args = parse_args(argv)
    try:
        settings = Settings.from_env()
        client = SearchAdminClient(settings.search_endpoint, DefaultAzureCredential())
        if args.command == "gql":
            run_gql(client, settings, args.query)
        else:
            run_view(client, settings, args.output, open_page=not args.no_open)
    except (SettingsError, GraphUnavailable) as error:
        log.error("ERROR: %s", error)
        return 1
    except SearchApiError as error:
        log.error("ERROR: %s", error)
        if error.status_code in (401, 403):
            log.error("Sign in with `az login`, and make sure your identity has the Search Index Data Reader role.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
