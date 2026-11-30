"""Command line entry point.

    python -m bootstrap                 # provision: documents, knowledge sources, knowledge base, agent
    python -m bootstrap evaluate        # ask the deployed agent the evaluation questions
    python -m bootstrap gql "MATCH ..." # run a GQL query against the entity graph
    python -m bootstrap reset           # delete the knowledge base and knowledge sources (to start over)

azd runs `provision` after `azd provision` (see hooks/postprovision.*). Both commands are safe to repeat.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence

from azure.core.credentials import TokenCredential
from azure.core.exceptions import HttpResponseError
from azure.identity import DefaultAzureCredential

from agent import agent, evaluate
from foundry_iq import clients, documents, graph_query, knowledge, verify

from .errors import summarize
from .local_env import write_web_env
from .retry import AuthorizationTimeout
from .settings import DOCUMENTS_DIR, ONTOLOGY_FILE, Settings, SettingsError

log = logging.getLogger("bootstrap")

STEPS = 6


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m bootstrap", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command")

    provision = commands.add_parser("provision", help="create the documents, knowledge base and agent (default)")
    provision.add_argument("--skip-upload", action="store_true", help="do not upload the documents again")
    provision.add_argument("--no-graph", action="store_true", help="do not create the entity-graph knowledge source")
    provision.add_argument("--skip-verify", action="store_true", help="do not run the retrieval smoke test")

    check = commands.add_parser("evaluate", help="ask the deployed agent the evaluation questions")
    check.add_argument("--question", action="append", metavar="ID", help="only this question, for example Q1")

    commands.add_parser(
        "reset", help="delete the knowledge base and the knowledge sources; the documents stay in Blob Storage"
    )

    query = commands.add_parser("gql", help="run a GQL query against the entity graph and print the rows")
    query.add_argument("query", help='for example "MATCH (d:Delivery) RETURN d.name AS delivery"')
    return parser


def step(number: int, title: str) -> None:
    log.info("[%d/%d] %s", number, STEPS, title)


def provision(settings: Settings, credential: TokenCredential, args: argparse.Namespace) -> None:
    index_client = clients.index_client(settings.search_endpoint, credential)
    sources = [settings.docs_source_name]

    # Part 1, the knowledge in Foundry IQ (steps 1 to 5): the code is in foundry_iq/ and uses the Azure AI Search SDK.
    step(1, "Uploading the documents")
    if args.skip_upload:
        log.info("  skipped")
    else:
        documents.sync_documents(settings, credential, DOCUMENTS_DIR)

    step(2, "Creating the knowledge sources")
    knowledge.create_knowledge_source(index_client, knowledge.docs_source_definition(settings))
    use_graph = settings.enable_entity_graph and not args.no_graph
    if use_graph:
        ontology = json.loads(ONTOLOGY_FILE.read_text(encoding="utf-8"))
        graph = knowledge.graph_source_definition(settings, ontology)
        if knowledge.try_create_graph_source(index_client, graph):
            sources.append(settings.graph_source_name)
    else:
        log.info("  entity graph disabled")

    step(3, "Waiting for ingestion (this takes a few minutes)")
    for name in sources:
        try:
            result = knowledge.wait_for_ingestion(index_client, name)
        except knowledge.IngestionError as error:
            if name == settings.docs_source_name:
                raise
            log.warning("  %s", error)
            continue
        log.info("  %s: %d items processed, %d failed", name, result.processed, result.failed)
        for message in result.errors:
            log.warning("    %s", message)
        if result.failed and name == settings.docs_source_name:
            raise knowledge.IngestionError(f"Knowledge source '{name}' failed to ingest {result.failed} documents.")

    step(4, "Creating the knowledge base")
    knowledge.ensure_knowledge_base(index_client, knowledge.knowledge_base_definition(settings, sources))

    step(5, "Checking retrieval")
    if args.skip_verify:
        log.info("  skipped")
    else:
        retrieval_client = clients.retrieval_client(settings.search_endpoint, credential, settings.knowledge_base_name)
        verify.smoke_test(retrieval_client, settings.knowledge_base_name)

    # Part 2, the agent in Foundry Agent Service (step 6): the code is in agent/ and uses the Foundry SDK.
    step(6, "Creating the agent")
    agent.create_agent_version(settings, credential)
    env_file = write_web_env(settings)
    log.info("\nReady. Run the chat app locally with the values in %s, or open the deployed web app.", env_file)


def run_evaluation(settings: Settings, credential: TokenCredential, args: argparse.Namespace) -> int:
    results = evaluate.run(settings, credential, args.question)
    failed = [result for result in results if not result.passed]
    log.info("\n%d of %d questions passed", len(results) - len(failed), len(results))
    return 1 if failed else 0


def run_reset(settings: Settings, credential: TokenCredential) -> None:
    log.info("Deleting the knowledge base and the knowledge sources")
    knowledge.delete_knowledge(clients.index_client(settings.search_endpoint, credential), settings)
    log.info("Done. Run the job again to create them from the current files.")


def run_graph_query(settings: Settings, credential: TokenCredential, query: str) -> None:
    index_client = clients.index_client(settings.search_endpoint, credential)
    graph_index = graph_query.graph_index_name(index_client, settings)
    graph_query.run_gql(clients.search_client(settings.search_endpoint, credential, graph_index), query)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse the command line; `provision` is the default command, so options may follow the module name directly."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments or (arguments[0].startswith("-") and arguments[0] not in ("-h", "--help")):
        arguments.insert(0, "provision")
    return build_parser().parse_args(arguments)


def main(argv: Sequence[str] | None = None) -> int:
    # Answers contain characters (minus signs, arrows) that a Windows console code page cannot print.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    for noisy in ("azure", "httpx", "httpx2"):  # the HTTP clients log every request at INFO
        logging.getLogger(noisy).setLevel(logging.WARNING)

    args = parse_args(argv)
    try:
        settings = Settings.from_env()
        credential = DefaultAzureCredential()
        if args.command == "evaluate":
            return run_evaluation(settings, credential, args)
        if args.command == "reset":
            run_reset(settings, credential)
            return 0
        if args.command == "gql":
            run_graph_query(settings, credential, args.query)
            return 0
        provision(settings, credential, args)
    except HttpResponseError as error:
        log.error("\nERROR: %s (HTTP %s)", summarize(error), error.status_code)
        return 1
    except (
        SettingsError,
        AuthorizationTimeout,
        graph_query.GraphNotReady,
        knowledge.IngestionError,
        verify.VerificationError,
    ) as error:
        log.error("\nERROR: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
