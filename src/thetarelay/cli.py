"""Command-line interface: `thetarelay proxy`, `judge` and `report`."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

import uvicorn

from .config import ConfigError, RouterConfig, default_turn_log
from .proxy import create_app
from .router import WEIGHTS


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="thetarelay",
        description="ThetaRelay: route coding-agent requests to a lite or a frontier model",
    )
    sub = parser.add_subparsers(dest="command")

    proxy = sub.add_parser("proxy", help="Start the routing proxy (default command)")
    proxy.add_argument("--host", help="Bind host (default: THETARELAY_HOST or 127.0.0.1)")
    proxy.add_argument("--port", type=int, help="Bind port (default: THETARELAY_PORT or 8788)")
    proxy.add_argument(
        "--preset", choices=["anthropic"], help="Defaults for a setup (THETARELAY_PRESET)"
    )
    proxy.add_argument("--debug", action="store_true", help="Print every routing decision")
    proxy.add_argument(
        "--no-headroom-middleware", action="store_true", help="Do not load Headroom compression"
    )

    rep = sub.add_parser("report", help="Summarise a turn log: actual cost vs frontier-only")
    rep.add_argument(
        "path",
        metavar="PATH",
        nargs="?",
        help="Turn log file (default: thetarelay's default turn log)",
    )
    rep.add_argument("--frontier-model", help="Model to price against (default: most common)")
    rep.add_argument("--offline", action="store_true", help="Do not fetch prices")
    rep.add_argument("--json", action="store_true", help="Print one JSON object")
    for k in ("input", "output", "cache-read", "cache-write"):
        rep.add_argument(f"--price-{k}", type=float, metavar="USD", help="USD per million tokens")

    args = parser.parse_args(argv)
    if args.command is None:
        args = parser.parse_args(["proxy", *(argv or [])])

    if args.command == "report":
        from . import report

        prices = None
        if (args.price_input is None) != (args.price_output is None):
            parser.error("--price-input and --price-output must be given together")
        if args.price_input is not None and args.price_output is not None:
            prices = {"input": args.price_input, "output": args.price_output}
            for k in ("cache_read", "cache_write"):
                if (v := getattr(args, f"price_{k}")) is not None:
                    prices[k] = v
        target = default_turn_log() if args.path is None else args.path
        if args.path is None and not target:
            parser.error("cannot find default turn log (no home directory); pass PATH")
        try:
            if args.path is None:
                rows, skipped = report.load_rotated(target)
                r = report.build_rows(
                    rows,
                    skipped,
                    frontier_model=args.frontier_model,
                    offline=args.offline,
                    prices=prices,
                )
            else:
                r = report.build(
                    args.path,
                    frontier_model=args.frontier_model,
                    offline=args.offline,
                    prices=prices,
                )
        except OSError as e:
            parser.error(f"cannot read {target}: {e}")
        print(json.dumps(r, indent=2) if args.json else report.format_text(r))
        return

    if getattr(args, "preset", None):
        os.environ["THETARELAY_PRESET"] = args.preset
    try:
        cfg = RouterConfig.from_env()
    except ConfigError as e:
        sys.exit(f"thetarelay: {e}")

    if args.host:
        cfg.host = args.host
    if args.port:
        cfg.port = args.port
    if args.debug:
        cfg.debug = True
    if args.no_headroom_middleware:
        cfg.enable_headroom_middleware = False

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    note = (
        " (OpenAI frontier models do not hand steps to the lite tier, so the triage step is off)"
        if cfg.route_mode_reason == "openai frontier model"
        else ""
    )
    judge_line = (
        f"built-in (logistic, {len(WEIGHTS['features'])} features) "
        f"(lite if P(easy) > {cfg.easy_threshold})"
    )
    turn_log = cfg.turn_log_path or "off"
    if cfg.turn_log_path:
        turn_log += "  (THETARELAY_TURN_LOG=off to disable)"
    print(
        f"thetarelay listening on http://{cfg.host}:{cfg.port}\n"
        + (f"  preset:   {cfg.preset}\n" if cfg.preset else "")
        + f"  judge:    {judge_line}\n"
        f"  lite:     {cfg.lite_model} at {cfg.lite_base_url}\n"
        f"  frontier: {cfg.frontier_model} at {cfg.frontier_base_url}\n"
        f"  route mode: {cfg.route_mode}{note}\n"
        f"  turn log: {turn_log}   debug: {'on' if cfg.debug else 'off'}",
        file=sys.stderr,
    )
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port, log_level="warning")


if __name__ == "__main__":
    main()
