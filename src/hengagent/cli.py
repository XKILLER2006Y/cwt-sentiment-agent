"""Command line entrypoint: demo, run, doctor, selftest."""

from __future__ import annotations

import argparse
import hashlib
import sys
import unittest
from pathlib import Path

from . import AUTHOR_EMAIL, PROJECT_NAME, VERSION
from . import watermark
from .config import load_config, project_root
from .pipeline import DEMO_DAYS, run_pipeline
from .util import LOG, env, load_env_file, setup_logging


def _print_summary(result) -> None:
    metrics = result.metrics
    methods = metrics.get("methods", {})
    logistic = methods.get("logistic", {})
    ridge = methods.get("ridge", {})
    majority = methods.get("majority", {})
    counts = result.manifest["counts"]
    price = result.manifest.get("price_error", {})
    source_map = result.manifest.get("sources", {}).get("social_per_exchange", {})

    print()
    print(f"{PROJECT_NAME} v{VERSION} — {AUTHOR_EMAIL}")
    print(f"mode       : {result.manifest['mode']}")
    print(f"window     : {result.manifest['window']}")
    print(
        "dataset    : "
        f"{counts['posts']} posts · {counts['news']} news · "
        f"{counts['bars']} bars · {counts['feature_rows']} feature rows"
    )
    for exchange, names in source_map.items():
        print(f"sources    : {exchange} = {', '.join(names) if names else 'none observed'}")
    print(
        "validation : "
        f"{counts['splits']} walk-forward splits · "
        f"{counts['predictions']} out-of-sample predictions"
    )
    if logistic:
        print(
            "logistic   : "
            f"direction acc {logistic['accuracy'] * 100:.1f}% · "
            f"balanced {logistic['balanced_accuracy'] * 100:.1f}% · "
            f"95% CI {logistic['ci_low'] * 100:.1f}–{logistic['ci_high'] * 100:.1f}%"
        )
    if majority:
        print(f"baseline   : majority-class acc {majority['accuracy'] * 100:.1f}%")
    if ridge:
        print(f"ridge      : MAE {ridge['mae']:.5f} · Spearman IC {ridge['ic']:+.3f}")
    if price.get("n"):
        print(
            "price n+1  : "
            f"MAE {price.get('mae_pct', 0):.3f}% of price · "
            f"MAPE {price['mape']:.3f}% (persistence {price.get('mape_naive', 0):.3f}%) · "
            f"{price['n']} predictions"
        )
    replayed = result.manifest.get("replayed_from_cache") or []
    if replayed:
        print(f"replayed   : {len(replayed)} source(s) served from the last successful pull")
        for entry in replayed:
            print(f"             · {entry}")
    print(f"report     : {result.report_path}")
    print(f"metrics    : {result.metrics_path}")


def _doctor() -> int:
    print(f"{PROJECT_NAME} v{VERSION}")
    print(f"python      : {sys.version.split()[0]}")
    root = project_root()
    print(f"project root: {root}")

    try:
        config = load_config(root)
    except Exception as exc:  # noqa: BLE001 - doctor reports, does not raise
        print(f"config      : FAIL — {exc}")
        return 1
    print(f"assets      : {len(config.assets)} across {', '.join(config.exchanges)}")
    print(f"bar minutes : {config.bar_minutes} · seed {config.seed}")

    social = config.sources.get("social", {}) or {}
    for exchange in config.exchanges:
        print(f"sources     : {exchange} = {', '.join(social.get(exchange, [])) or 'none declared'}")

    actors = config.sources.get("apify", {}) or {}
    for key in ("lihkg", "naver", "telegram"):
        block = actors.get(key, {}) or {}
        if block:
            print(f"actor       : {key:<8} {block.get('actor', '')}")

    for name in ("APIFY_TOKEN", "EXA_API_KEY", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        value = env(name)
        if name.endswith("TOKEN") or name.endswith("KEY"):
            state = "set" if value else "missing"
        else:
            state = "set" if value else "—"
        print(f"{name:<12}: {state}")

    dotenv = root / ".env"
    if dotenv.is_file():
        loaded = load_env_file(dotenv)
        print(f".env        : {dotenv.name} with {len(loaded)} key(s) · real environment wins")
    else:
        print(".env        : not present · copy .env.example to .env, or export the variables")

    out_dir = root / "out"
    writable = True
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        probe = out_dir / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        print(f"out dir     : writable ({out_dir})")
    except OSError as exc:
        writable = False
        print(f"out dir     : FAIL — {exc}")

    if env("APIFY_TOKEN") and env("EXA_API_KEY"):
        print("live mode   : ready (Apify + Exa present)")
    elif env("APIFY_TOKEN") or env("EXA_API_KEY"):
        print("live mode   : partial — missing token means that source is skipped, prices still load")
    else:
        print("live mode   : price-only (Yahoo needs no key) · demo mode needs nothing")
    return 0 if writable else 1


def _verify(raw_path: str) -> int:
    target = Path(raw_path)
    if not target.exists():
        print(f"missing     : {target}")
        return 1
    text = target.read_text(encoding="utf-8")
    facts = watermark.verify(text)
    print(f"report      : {target}")
    print(f"author meta : {'ok' if facts['author_meta'] else 'MISSING'}")
    print(f"title mark  : {'ok' if facts['title_mark'] else 'MISSING'}")
    print(f"wm layers   : {facts['wm_nodes']} visible · {facts['svg_text']} svg tiles")
    print(f"guard       : {'ok' if facts['guard'] else 'MISSING'}")
    print(f"payload     : {'ok' if facts['payload'] else 'MISSING'}")

    sidecar = target.with_suffix(target.suffix + ".sha256")
    if sidecar.exists():
        expected = sidecar.read_text(encoding="utf-8").split()[0]
        actual = hashlib.sha256(text.encode("utf-8")).hexdigest()
        same = expected == actual
        print(f"sha256      : {'match' if same else 'CHANGED since generation'}")
    else:
        # Write_report always emits this file, so its absence is evidence of an
        # edit, not a reason to skip the check.
        same = False
        print("sha256      : MISSING (deleted, not generated)")
    print(f"verdict     : {'watermark intact' if facts['intact'] and same else 'tampered or incomplete'}")
    return 0 if facts["intact"] and same else 1


def _selftest() -> int:
    root = Path(__file__).resolve().parents[2]
    suite = unittest.TestLoader().discover(str(root / "tests"), top_level_dir=str(root))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hengagent",
        description=(
            "CWT HengSeng sentiment agent: social + news features, "
            "walk-forward next-bar prediction, HTML report."
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")

    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="run the deterministic offline fixture")
    demo.add_argument("--days", type=int, default=DEMO_DAYS, help=f"business days (default {DEMO_DAYS})")
    demo.add_argument("--out", default="out", help="artifact directory (default: out)")

    live = sub.add_parser("run", help="run against live Apify, Exa and Yahoo data")
    live.add_argument("--days", type=int, default=10, help="news lookback days (default 10)")
    live.add_argument("--out", default="out", help="artifact directory (default: out)")

    sub.add_parser("doctor", help="check config, tokens and output directory")
    sub.add_parser("selftest", help="run the unit test suite")
    verify = sub.add_parser("verify", help="check the report watermark and sha256 sidecar")
    verify.add_argument("path", nargs="?", default="out/report.html", help="report path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(args.verbose)

    # `.env` is how the docs tell a reviewer to supply credentials, so it has to
    # be honoured before anything reads an environment variable.
    load_env_file(project_root() / ".env")

    try:
        if args.command == "demo":
            config = load_config()
            result = run_pipeline(config, mode="demo", out_dir=Path(args.out), days=args.days)
            _print_summary(result)
            return 0

        if args.command == "run":
            config = load_config()
            result = run_pipeline(config, mode="live", out_dir=Path(args.out), days=args.days)
            _print_summary(result)
            return 0

        if args.command == "doctor":
            return _doctor()

        if args.command == "selftest":
            return _selftest()

        if args.command == "verify":
            return _verify(args.path)

    except Exception as exc:  # noqa: BLE001 - CLI boundary
        if args.verbose:
            LOG.exception("run failed")
        else:
            LOG.error("%s", exc)
        return 1

    LOG.error("unknown command: %s", args.command)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
