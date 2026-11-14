import argparse
import os

from baseline.store.sqlite import SQLiteRepository


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="baseline")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init")
    api = subcommands.add_parser("serve-api")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    subcommands.add_parser("serve-mcp")
    process = subcommands.add_parser("process")
    process.add_argument("--pending", action="store_true")
    process.add_argument("--document-id")
    process.add_argument("--mode", choices=["fixture", "live"], required=True)
    discover = subcommands.add_parser("discover")
    discover.add_argument("--mode", choices=["fixture", "live"], required=True)
    args = parser.parse_args(argv)
    path = os.environ.get("BASELINE_DB_PATH", "data/baseline.sqlite3")
    if args.command == "init":
        SQLiteRepository(path)
        print(f"Database initialized: {path}")
        return 0
    if args.command == "serve-api":
        import uvicorn

        from baseline.api.server import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port)
        return 0
    repo = SQLiteRepository(path)
    if args.command == "serve-mcp":
        from baseline.mcp_server import create_server
        from baseline.services.commands import CommandService
        from baseline.services.query import QueryService

        create_server(QueryService(repo), CommandService(repo)).run()
        return 0
    from baseline.services.commands import CommandService

    service = CommandService(repo)
    if args.command == "process":
        if bool(args.pending) == bool(args.document_id):
            parser.error("provide exactly one of --pending or --document-id")
        documents = (
            [repo.get_document(args.document_id)]
            if args.document_id
            else [document for document in repo.list_documents() if document.status == "pending"]
        )
        if any(document is None for document in documents):
            parser.error("document not found")
        failed = False
        for document in documents:
            result = service.process(document.id, args.mode)
            print(f"{document.id}: {result['claim_count']} claims, {result['case_count']} cases")
            if result["errors"]:
                failed = True
                print(f"  {len(result['errors'])} extraction segment(s) failed")
        return int(failed)
    if args.command == "discover":
        pattern_ids = service.discover(args.mode)
        print(f"Discovered {len(pattern_ids)} patterns ({args.mode})")
        return 0
    return 2
