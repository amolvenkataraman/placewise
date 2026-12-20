"""The commands that serve on this machine: `placewise serve` runs the local service / web server
(HTTP JSON API); `placewise sandbox` serves the Sandbox map of the installed packs on loopback."""

import argparse

from ._common import count, open_store, subparser


def _port(text):
    try:
        port = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a port number: {text!r}") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be 0-65535")
    return port


def add_serve(commands):
    from placewise.constants import server as server_const

    sub = subparser(commands, "serve", "run the local service / web server (HTTP JSON API)")
    sub.add_argument("--host", help="address to listen on (default 127.0.0.1; others require API keys)")
    sub.add_argument("--port", type=_port, help="TCP port (default 8770)")
    sub.add_argument("--socket", metavar="PATH", help="listen on a Unix socket instead of TCP (POSIX)")
    sub.add_argument(
        "--cache-size",
        type=count,
        default=server_const.DEFAULT_CACHE_SIZE,
        help=f"results cached in RAM (default {server_const.DEFAULT_CACHE_SIZE}; 0 disables)",
    )
    sub.add_argument("--keys-file", metavar="PATH", help="API keys file (default: per-user config dir)")
    sub.add_argument(
        "--cors-origin",
        action="append",
        metavar="ORIGIN",
        help="a browser origin allowed to call the API, e.g. https://app.example (repeatable)",
    )
    sub.add_argument(
        "--require-keys",
        action="store_const",
        const=True,
        default=None,
        help="require API keys even on loopback (behind a reverse proxy on this machine)",
    )
    sub.set_defaults(handler=_cmd_serve)


def _cmd_serve(args):
    from placewise import service
    from placewise.config import load_settings

    # placewise.toml and PLACEWISE_* first (worldview lock, CORS, log_coordinates ...); options win
    server, data = {}, {}
    if args.host is not None:
        server["host"] = args.host
    if args.port:  # 0 (any free port) isn't a valid server.port setting, so it goes direct
        server["port"] = args.port
    if args.cors_origin:
        server["cors_origins"] = tuple(args.cors_origin)
    if args.data_dir is not None:
        data["data_dir"] = args.data_dir
    if args.index_url is not None:
        data["index_url"] = args.index_url
    if args.offline:
        data["offline"] = True
    settings = load_settings(server=server, data=data)
    extra = {"port": 0} if args.port == 0 else {}
    service.serve(
        settings=settings,
        cache_size=args.cache_size,
        socket_path=args.socket,
        keys_file=args.keys_file,
        require_keys=args.require_keys,
        **extra,
    )


def add_sandbox(commands):
    from placewise.constants import server as server_const

    sub = subparser(commands, "sandbox", "serve the Sandbox, a local map of the pack data (loopback)")
    sub.add_argument(
        "--host", default="127.0.0.1", help="loopback address to listen on: 127.0.0.1 (default) or ::1"
    )
    sub.add_argument(
        "--port",
        type=_port,
        default=server_const.SANDBOX_PORT,
        help=f"TCP port, or the next free one (default {server_const.SANDBOX_PORT}; 0 picks any)",
    )
    sub.add_argument("--web-dir", metavar="DIR", help="a Vite build of web/sandbox (default: the bundled)")
    sub.add_argument(
        "--decisions",
        metavar="DIR",
        help="placewise-data's decisions/ folder, served read-only for review (default: "
        "$PLACEWISE_DECISIONS, else ../placewise-data/decisions beside a source checkout)",
    )
    sub.add_argument(
        "--coverage",
        metavar="FILE",
        help="the coverage report behind the data views, instead of the release's own "
        "(coverage-<version>.json; default: $PLACEWISE_COVERAGE, else the release's)",
    )
    sub.add_argument("--open", action="store_true", help="open the Sandbox in the default browser")
    sub.add_argument(
        "--packs",
        nargs="+",
        metavar="DIR",
        help="serve these packs (pack files, directories or folders of them) and never fetch any; so does "
        "--data-dir, with the packs installed there. Without either, the page asks before it fetches the "
        "release's packs into a private folder in the system's temporary directory",
    )
    sub.set_defaults(handler=_cmd_sandbox)


def _cmd_sandbox(args):
    from placewise.service.sandbox import (
        WEB_DIR,
        cache_folder,
        check_coverage,
        check_decisions,
        check_loopback,
        check_web,
        default_coverage,
        default_decisions,
        make_sandbox_server,
    )
    from placewise.service.server import run
    from placewise.store.paths import pack_dirs

    check_loopback(args.host)  # before opening anything
    web = check_web(args.web_dir or WEB_DIR)
    decisions = args.decisions or default_decisions()
    if decisions is not None:
        decisions = check_decisions(decisions)
    settings = _sandbox_settings(args)
    packs, cache = (), None
    if args.packs:
        packs = pack_dirs(args.packs)
    elif args.data_dir is not None:
        installed = open_store(args).layout.packs
        packs = pack_dirs([installed]) if installed.is_dir() else []
        if not packs:
            raise ValueError(f"no packs installed in {args.data_dir}; leave --data-dir out to fetch them")
    else:
        cache = cache_folder()
    coverage = args.coverage or default_coverage(packs)
    if coverage is not None:
        coverage = check_coverage(coverage)
    server = make_sandbox_server(
        None,  # /v1 answers from the packs served, and never fetches one
        settings,
        web=web,
        packs=packs,
        cache=cache,
        decisions=decisions,
        coverage=coverage,
        host=args.host,
        port=args.port,
    )
    notes = [f"{len(packs)} packs" if cache is None else f"packs are kept in {cache}"]
    notes += [f"decisions: {decisions}"] if decisions else []
    notes += [f"coverage: {coverage}"] if coverage else []
    print(f"placewise sandbox: {server.url}/ ({'; '.join(notes)}; Ctrl-C stops)", flush=True)
    if args.port and server.server_port != args.port:
        print(f"(port {args.port} is taken, so this one is on {server.server_port})", flush=True)
    if cache is not None:
        print("Nothing is downloaded until you press start in the page.", flush=True)
    if args.open:
        import webbrowser

        webbrowser.open(f"{server.url}/")
    run(server)


def _sandbox_settings(args):
    from placewise.config import load_settings

    data = {}
    if args.index_url is not None:
        data["index_url"] = args.index_url
    if args.offline:
        data["offline"] = True
    return load_settings(data=data)
