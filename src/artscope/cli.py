from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from artscope import __version__, public_data
from artscope.acquisition import build_radar
from artscope.agents.orchestrator import run_pipeline
from artscope.config import Config, load_config
from artscope.db import Database
from artscope.digest import (
    build_digest,
    render_digest_html,
    render_digest_json,
    render_digest_markdown,
)
from artscope.evidence import utc_now, verify_bundle
from artscope.graph.provenance import (
    audit as audit_provenance,
    screen_provenance_text,
)
from artscope.graph.store import get_graph_store
from artscope.high_end import HIGH_END_TIERS, load_high_end_auctions
from artscope.ledger import (
    diff_observations,
    export_csv,
    export_json,
    record_feed,
    summarize_ledger,
)
from artscope.live_listings import load_buy_now
from artscope.paths import repo_root
from artscope.portfolio import (
    ALLOWED_PROVENANCE_STATUS,
    add_holding,
    export_portfolio_csv,
    export_portfolio_json,
    remove_holding,
    summarize_portfolio,
)
from artscope.report import render_html, render_markdown
from artscope.skills_loader import discover_skills
from artscope.sources import getty, museum_live
from artscope.sources.registry import build_adapters
from artscope.valuation.costs import calculate_costs
from artscope.watchlist import add_watch, remove_watch, scan_alerts


def _load_seed(config: Config) -> dict:
    db = Database(config.db_path)
    graph = get_graph_store(config.db_path)
    # Prefer bundled data dir
    from artscope.paths import data_dir
    src = data_dir() / "sample_artists.json"
    if not src.is_file():
        db.close(); graph.close()
        raise FileNotFoundError(f"bundled seed artists not found: {src}")
    artists = json.loads(src.read_text(encoding="utf-8"))

    from artscope.normalize import normalize_artist
    from artscope.graph.ontology import (
        ACQUIRED_BY, ARTIST, ARTWORK, CREATED, INFLUENCED, RELATED_TO, SOURCE,
    )

    merged: dict[str, dict] = {}
    for a in artists:
        key = normalize_artist(a["name"])
        if key not in merged:
            merged[key] = a

    nodes = 0
    edges = 0
    for key, a in merged.items():
        node_id = f"artist:{key}"
        graph.upsert_node(
            node_id, ARTIST, a["name"],
            {
                "movement": a.get("movement"),
                "tags": a.get("tags", []),
                "birth": a.get("birth"),
                "death": a.get("death"),
                "nationality": a.get("nationality"),
                "tier": a.get("tier", 2),
                "exhibitions_count": a.get("exhibitions_count", 0),
                "narrative": a.get("narrative", ""),
                "source_url": a.get("source_url", ""),
                "retrieved_at": utc_now(),
                "reception_quote": a.get("reception_quote"),
                "reception_quote_gap": a.get("reception_quote_gap"),
            },
        )
        nodes += 1
        for edge in a.get("influence_edges", []) or []:
            target_key = normalize_artist(edge.get("to", ""))
            if not target_key:
                continue
            graph.add_edge(
                node_id, f"artist:{target_key}", edge.get("type", INFLUENCED),
                {"confidence": edge.get("confidence", 0.5)},
            )
            edges += 1

    # Derive undirected adjacency from shared movements and art-historical
    # tags. These are discovery hints, not claims of direct influence.
    by_movement: dict[str, list[str]] = {}
    by_tag: dict[str, list[str]] = {}
    for key, a in merged.items():
        mv = (a.get("movement") or "").strip()
        if mv:
            by_movement.setdefault(mv, []).append(key)
        for tag in a.get("tags", []) or []:
            if tag:
                by_tag.setdefault(str(tag), []).append(key)

    seen_pairs: set[tuple[str, str]] = set()
    for label, grouped in (("movement", by_movement), ("tag", by_tag)):
        for basis_value, keys in grouped.items():
            for i, k1 in enumerate(keys):
                for k2 in keys[i + 1:]:
                    pair = tuple(sorted((k1, k2)))
                    if pair in seen_pairs:
                        continue
                    seen_pairs.add(pair)
                    for src, dst in ((k1, k2), (k2, k1)):
                        graph.add_edge(
                            f"artist:{src}", f"artist:{dst}", RELATED_TO,
                            {
                                "confidence": 0.4,
                                "basis": f"shared {label}: {basis_value}",
                            },
                        )
                        edges += 1

    # Synthetic custody fixtures exercise the provenance contract offline.
    # Every event is explicitly labeled synthetic and must be verified against
    # primary archives before it is treated as evidence of real ownership.
    for i in range(5):
        graph.upsert_node(
            f"party:seed-{i}", SOURCE, f"Synthetic custodian {i + 1}",
            {"synthetic": True, "source_url": "local://seed/provenance",
             "retrieved_at": utc_now()},
        )
        nodes += 1

    for key, a in merged.items():
        artwork_id = f"artwork:seed-{key}"
        graph.upsert_node(
            artwork_id, ARTWORK, f"Synthetic work for {a['name']}",
            {"synthetic": True, "artist": a["name"],
             "source_url": "local://seed/provenance", "retrieved_at": utc_now()},
        )
        nodes += 1
        graph.add_edge(
            f"artist:{key}", artwork_id, CREATED,
            {"synthetic": True, "source_url": "local://seed/provenance",
             "retrieved_at": utc_now()},
        )
        edges += 1
        for i, year in enumerate((1950, 1970, 1990, 2010, 2024)):
            graph.add_edge(
                artwork_id, f"party:seed-{i}", ACQUIRED_BY,
                {
                    "year": year,
                    "documented": True,
                    "synthetic": True,
                    "source_url": "local://seed/provenance",
                    "retrieved_at": utc_now(),
                },
            )
            edges += 1

    # Seed lots into db
    lots_path = data_dir() / "sample_lots.json"
    lot_count = 0
    if lots_path.is_file():
        for lot in json.loads(lots_path.read_text(encoding="utf-8")):
            db.upsert_lot(lot)
            lot_count += 1

    db.close()
    graph.close()
    return {
        "artists": len(merged),
        "nodes": nodes,
        "edges": edges,
        "lots": lot_count,
    }


def cmd_init(args: argparse.Namespace) -> int:
    config = load_config().ensure()
    try:
        result = _load_seed(config)
    except (OSError, ValueError, KeyError) as exc:
        print(f"init failed: {exc}", file=sys.stderr)
        return 1
    print(f"ArtScope home: {config.home}")
    print(f"Database: {config.db_path}")
    print(f"Seeded: {result}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    config = load_config()
    print(f"artscope {__version__}")
    print(f"home: {config.home}")
    print(f"network: {'enabled' if config.enable_network else 'disabled'}")
    print(f"llm: {'configured' if config.llm_base_url else 'not configured (templated narrative)'}")
    print(f"neo4j: {'configured' if config.neo4j_uri else 'not configured (sqlite graph)'}")
    print(f"mcp servers: {len(config.mcp_servers)}")
    print("optional extras:")
    for mod in ["httpx", "bs4", "pandas", "numpy", "statsmodels", "neo4j", "open_clip", "faiss"]:
        try:
            __import__(mod)
            print(f"  {mod}: installed")
        except ImportError:
            print(f"  {mod}: not installed")
    print("sources:")
    for adapter in build_adapters(config):
        print(f"  {adapter.name}: {adapter.status().value}")
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    config = load_config()
    for adapter in build_adapters(config):
        print(f"{adapter.name}\t{adapter.status().value}")
    return 0


def cmd_public_data(args: argparse.Namespace) -> int:
    if args.public_command == "status":
        snapshot = public_data.load_snapshot()
        print(f"retrieved_at: {snapshot['sources'].get('retrieved_at', 'unknown')}")
        for source in public_data.source_catalog():
            print(
                f"{source.get('name')}\t{source.get('records', 0)} records\t"
                f"{source.get('license')}"
            )
        for gap in public_data.collection_gaps():
            print(f"gap: {gap}")
        if not public_data.source_catalog():
            print("no public snapshots found; run `artscope public-data refresh`")
        return 0

    if args.public_command == "refresh":
        script = repo_root() / "scripts" / "fetch_public_data.py"
        if not script.is_file():
            print(
                f"refresher not found: {script}\n"
                "Run `python scripts/fetch_public_data.py` from a source checkout.",
                file=sys.stderr,
            )
            return 1
        command = [sys.executable, str(script), "--limit", str(args.limit)]
        if args.artists:
            command.extend(["--artists", args.artists])
        return subprocess.run(command, check=False).returncode
    return 0


def cmd_skills(args: argparse.Namespace) -> int:
    skills = discover_skills()
    if args.skills_command == "list":
        for s in skills:
            print(f"{s.name}\t{s.description[:60]}")
        if not skills:
            print("no skills discovered")
        return 0
    if args.skills_command == "show":
        target = next((s for s in skills if s.name == args.name), None)
        if not target:
            print(f"skill not found: {args.name}", file=sys.stderr)
            return 1
        print(target.body)
        return 0
    return 0


def cmd_research(args: argparse.Namespace) -> int:
    config = load_config()
    if getattr(args, "offline", False):
        config.enable_network = False
    query = {
        "artist": args.artist,
        "window_months": args.window_months,
        "limit": args.limit,
    }
    brief, run_id = run_pipeline(config, query)
    if args.json:
        print(json.dumps(brief.to_dict(), indent=2, default=str))
    else:
        print(render_markdown(brief))
        print(f"\nrun_id: {run_id}")
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    return cmd_research(argparse.Namespace(
        artist=args.artist,
        window_months=args.window_months,
        limit=args.limit,
        json=args.json,
        offline=getattr(args, "offline", False),
    ))


def cmd_runs(args: argparse.Namespace) -> int:
    config = load_config()
    db = Database(config.db_path)
    if args.runs_command == "list":
        for row in db.list_runs():
            print(f"{row['id']}\t{row['status']}\t{row['started_at']}\t{row['query_json'][:60]}")
    elif args.runs_command == "show":
        row = db.get_run(args.run_id)
        if not row:
            print(f"run not found: {args.run_id}", file=sys.stderr)
            return 1
        path = config.runs_dir / args.run_id / "brief.json"
        brief = None
        if path.is_file():
            from artscope.models import Brief
            try:
                brief = Brief.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
                print(f"brief.json unreadable ({exc}); showing database row",
                      file=sys.stderr)
        if brief is not None:
            print(render_markdown(brief))
        else:
            print(json.dumps(dict(row), indent=2, default=str))
    elif args.runs_command == "verify":
        result = verify_bundle(config.runs_dir / args.run_id)
        print(json.dumps(result, indent=2))
        db.close()
        return 0 if result["valid"] else 1
    elif args.runs_command == "export":
        path = config.runs_dir / args.run_id / "brief.json"
        if not path.is_file():
            print(f"brief.json not found for run {args.run_id}", file=sys.stderr)
            db.close()
            return 1
        from artscope.models import Brief
        raw = json.loads(path.read_text(encoding="utf-8"))
        brief = Brief.from_dict(raw)
        if args.format == "html":
            rendered = render_html(brief)
        elif args.format == "json":
            rendered = json.dumps(raw, indent=2, ensure_ascii=False, default=str)
        else:
            rendered = render_markdown(brief)
        if args.output:
            target = Path(args.output)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(rendered, encoding="utf-8")
            print(f"exported {args.format} brief for {args.run_id} to {target}")
        else:
            print(rendered)
    db.close()
    return 0


def cmd_graph(args: argparse.Namespace) -> int:
    config = load_config()
    graph = get_graph_store(config.db_path)
    if args.graph_command == "stats":
        print(json.dumps(graph.stats()))
    elif args.graph_command == "nodes":
        for node in graph.all_nodes(args.type):
            print(f"{node.id}\t{node.type}\t{node.label}")
    elif args.graph_command == "neighbors":
        edges = graph.neighbors(args.id, edge_type=args.type, direction=args.direction)
        print(json.dumps(edges, indent=2, default=str))
    elif args.graph_command == "audit":
        risk = audit_provenance(graph, args.artwork_id)
        print(json.dumps({
            "artwork_id": args.artwork_id,
            "flags": risk.flags,
            "coverage_gaps": risk.coverage_gaps,
            "checked_databases": risk.checked_databases,
            "chain": risk.chain,
        }, indent=2, default=str))
    elif args.graph_command == "screen-text":
        print(json.dumps(screen_provenance_text(args.text), indent=2))
    graph.close()
    return 0


def cmd_getty(args: argparse.Namespace) -> int:
    config = load_config()
    if getattr(args, "offline", False):
        config.enable_network = False
    result = getty.lookup(args.name, vocab=args.vocab, limit=args.limit, config=config)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def cmd_museum(args: argparse.Namespace) -> int:
    config = load_config()
    if getattr(args, "offline", False):
        config.enable_network = False
    result = museum_live.search_museums(args.artist, limit=args.limit, config=config)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def cmd_watchlist(args: argparse.Namespace) -> int:
    config = load_config()
    db = Database(config.db_path)
    try:
        if args.watchlist_command == "add":
            entry = add_watch(
                db,
                args.artist,
                max_price_usd=args.max_price,
                min_drop_pct=args.min_drop_pct,
                note=args.note or "",
            )
            print(json.dumps(entry, indent=2))
        elif args.watchlist_command == "list":
            print(json.dumps(db.list_watchlist(), indent=2))
        elif args.watchlist_command == "remove":
            removed = remove_watch(db, args.artist)
            print(json.dumps({"artist": args.artist, "removed": removed}))
        elif args.watchlist_command == "scan":
            print(json.dumps(scan_alerts(db, limit=args.limit), indent=2))
        elif args.watchlist_command == "digest":
            digest = build_digest(db, limit=args.limit)
            if args.format == "html":
                rendered = render_digest_html(digest)
            elif args.format == "json":
                rendered = render_digest_json(digest)
            else:
                rendered = render_digest_markdown(digest)
            if args.output:
                target = Path(args.output)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(rendered, encoding="utf-8")
                print(f"exported {args.format} digest to {target}")
            else:
                print(rendered)
    except ValueError as exc:
        print(f"watchlist error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0


def cmd_calc(args: argparse.Namespace) -> int:
    try:
        breakdown = calculate_costs(
            args.price,
            buyers_premium_pct=args.buyers_premium_pct,
            tax_pct=args.tax_pct,
            shipping_and_insurance_usd=args.shipping,
            framing_and_conservation_usd=args.conservation,
            seller_commission_pct=args.seller_commission_pct,
            resale_misc_cost_usd=args.resale_misc,
            holding_years=args.holding_years,
            annual_holding_cost_usd=args.annual_holding_cost,
            target_resale_usd=args.target_resale,
        )
    except ValueError as exc:
        print(f"calc error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(breakdown.to_dict(), indent=2))
    return 0


def cmd_high_end(args: argparse.Namespace) -> int:
    config = load_config()
    if getattr(args, "offline", False):
        config.enable_network = False
    feed = load_high_end_auctions(
        {
            "tier": args.tier,
            "min_estimate_usd": args.min_usd,
            "max_estimate_usd": args.max_usd,
            "status": args.status,
            "search": args.search,
            "limit": args.limit,
        },
        config=config,
    )
    print(json.dumps(feed.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_portfolio(args: argparse.Namespace) -> int:
    config = load_config()
    db = Database(config.db_path)
    try:
        if args.portfolio_command == "add":
            holding = add_holding(
                db,
                args.artist,
                args.title,
                year=args.year,
                medium=args.medium,
                acquisition_date=args.acquisition_date,
                acquisition_cost_usd=args.cost,
                insurance_value_usd=args.insurance,
                provenance_status=args.provenance_status,
                source_url=args.source_url,
                notes=args.notes,
            )
            print(json.dumps(holding, indent=2))
        elif args.portfolio_command == "list":
            print(json.dumps(db.list_holdings(), indent=2))
        elif args.portfolio_command == "remove":
            print(json.dumps({"holding_key": args.key, "removed": remove_holding(db, args.key)}))
        elif args.portfolio_command == "summary":
            print(json.dumps(summarize_portfolio(db), indent=2))
        elif args.portfolio_command == "export":
            holdings = db.list_holdings()
            rendered = export_portfolio_csv(holdings) if args.format == "csv" else export_portfolio_json(holdings)
            if args.output:
                target = Path(args.output)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(rendered, encoding="utf-8")
                print(f"exported {len(holdings)} holding(s) to {target}")
            else:
                print(rendered, end="" if rendered.endswith("\n") else "\n")
    except ValueError as exc:
        print(f"portfolio error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    return 0


def cmd_desktop(args: argparse.Namespace) -> int:
    from artscope.desktop import launch_desktop
    return launch_desktop()


def cmd_review(args: argparse.Namespace) -> int:
    config = load_config()
    db = Database(config.db_path)
    db.add_review(args.run_id, args.decision, args.note or "", utc_now())
    db.close()
    print(f"recorded review for {args.run_id}: {args.decision}")
    return 0


def _filter_ledger_rows(
    rows: list[dict],
    artist: str | None = None,
    anomaly: str | None = None,
) -> list[dict]:
    out = rows
    if artist:
        needle = artist.casefold().strip()
        out = [row for row in out if needle in str(row.get("artist") or "").casefold()]
    if anomaly:
        out = [
            row for row in out
            if anomaly in [str(flag) for flag in (row.get("anomaly_flags") or [])]
        ]
    return out


def cmd_ledger(args: argparse.Namespace) -> int:
    config = load_config()
    db = Database(config.db_path)
    if args.ledger_command == "snapshot":
        if args.offline:
            config.enable_network = False
        feed = load_buy_now({"limit": args.limit}, config=config).to_dict()
        count = record_feed(db, feed)
        if getattr(args, "include_high_end", False):
            high_feed = load_high_end_auctions(
                {"tier": args.tier, "limit": args.limit},
                config=config,
            )
            count += record_feed(
                db,
                {"listings": [lot.to_ledger_item() for lot in high_feed.lots]},
            )
        print(f"recorded {count} opportunity observation(s)")
    elif args.ledger_command == "list":
        rows = db.list_ledger_observations(limit=args.limit)
        print(export_json(rows))
    elif args.ledger_command == "stats":
        rows = db.list_ledger_observations(limit=args.limit)
        print(json.dumps(summarize_ledger(rows), indent=2))
    elif args.ledger_command == "changes":
        rows = db.list_ledger_observations(limit=args.limit)
        print(export_json(diff_observations(rows)))
    elif args.ledger_command == "export":
        rows = _filter_ledger_rows(
            db.list_ledger_observations(limit=args.limit),
            artist=args.artist,
            anomaly=args.anomaly,
        )
        rendered = export_csv(rows) if args.format == "csv" else export_json(rows)
        if args.output:
            target = Path(args.output)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(rendered, encoding="utf-8")
            print(f"exported {len(rows)} observation(s) to {target}")
        else:
            print(rendered, end="" if rendered.endswith("\n") else "\n")
    db.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="artscope", description="ArtScope CLI")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init").set_defaults(func=cmd_init)
    sub.add_parser("doctor").set_defaults(func=cmd_doctor)

    p_src = sub.add_parser("sources")
    src_sub = p_src.add_subparsers(dest="sources_command", required=True)
    src_sub.add_parser("status")
    p_src.set_defaults(func=cmd_sources)

    p_public = sub.add_parser(
        "public-data", help="inspect or refresh bundled open public records"
    )
    public_sub = p_public.add_subparsers(dest="public_command", required=True)
    public_sub.add_parser("status")
    p_refresh = public_sub.add_parser("refresh")
    p_refresh.add_argument("--limit", type=int, default=8)
    p_refresh.add_argument("--artists", default="")
    p_public.set_defaults(func=cmd_public_data)

    p_skills = sub.add_parser("skills")
    skills_sub = p_skills.add_subparsers(dest="skills_command", required=True)
    skills_sub.add_parser("list")
    show = skills_sub.add_parser("show")
    show.add_argument("name")
    p_skills.set_defaults(func=cmd_skills)

    def _add_research_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--artist", required=True)
        p.add_argument("--window-months", type=int, default=24)
        p.add_argument("--limit", type=int, default=50)
        p.add_argument("--json", action="store_true")
        p.add_argument("--offline", action="store_true",
                       help="disable all network adapters for this run")

    p_research = sub.add_parser("research")
    research_sub = p_research.add_subparsers(dest="research_command", required=True)
    p_artist = research_sub.add_parser("artist")
    _add_research_args(p_artist)
    p_research.set_defaults(func=cmd_research)

    p_watch = sub.add_parser("watch")
    _add_research_args(p_watch)
    p_watch.set_defaults(func=cmd_watch)

    p_runs = sub.add_parser("runs")
    runs_sub = p_runs.add_subparsers(dest="runs_command", required=True)
    runs_sub.add_parser("list")
    show_run = runs_sub.add_parser("show")
    show_run.add_argument("--run-id", required=True)
    verify_run = runs_sub.add_parser("verify", help="verify sha256 manifest hash chain for a run")
    verify_run.add_argument("--run-id", required=True)
    export_run = runs_sub.add_parser("export", help="export a saved run brief as Markdown, HTML, or JSON")
    export_run.add_argument("--run-id", required=True)
    export_run.add_argument("--format", choices=["md", "html", "json"], default="html")
    export_run.add_argument("--output")
    p_runs.set_defaults(func=cmd_runs)

    p_graph = sub.add_parser("graph")
    graph_sub = p_graph.add_subparsers(dest="graph_command", required=True)
    graph_sub.add_parser("stats")
    nodes = graph_sub.add_parser("nodes")
    nodes.add_argument("--type")
    neighbors = graph_sub.add_parser("neighbors", help="inspect edges adjacent to a graph node")
    neighbors.add_argument("--id", required=True)
    neighbors.add_argument("--type")
    neighbors.add_argument("--direction", choices=["out", "in"], default="out")
    audit_cmd = graph_sub.add_parser("audit", help="run provenance risk-window audit on an artwork node")
    audit_cmd.add_argument("--artwork-id", required=True)
    screen_cmd = graph_sub.add_parser("screen-text", help="screen free-text provenance narrative for risk-window cues")
    screen_cmd.add_argument("--text", required=True)
    p_graph.set_defaults(func=cmd_graph)

    p_getty = sub.add_parser("getty", help="query Getty Vocabularies (ULAN/AAT) open linked data")
    getty_sub = p_getty.add_subparsers(dest="getty_command", required=True)
    getty_lookup = getty_sub.add_parser("lookup")
    getty_lookup.add_argument("--name", required=True)
    getty_lookup.add_argument("--vocab", choices=["ulan", "aat"], default="ulan")
    getty_lookup.add_argument("--limit", type=int, default=5)
    getty_lookup.add_argument("--offline", action="store_true")
    p_getty.set_defaults(func=cmd_getty)

    p_museum = sub.add_parser("museum", help="query keyless CC0 Art Institute of Chicago and Met v1.1 APIs")
    museum_sub = p_museum.add_subparsers(dest="museum_command", required=True)
    museum_lookup = museum_sub.add_parser("lookup")
    museum_lookup.add_argument("--artist", required=True)
    museum_lookup.add_argument("--limit", type=int, default=5)
    museum_lookup.add_argument("--offline", action="store_true")
    p_museum.set_defaults(func=cmd_museum)

    p_watch_list = sub.add_parser("watchlist", help="manage persistent artist watchlist and alert scans")
    wl_sub = p_watch_list.add_subparsers(dest="watchlist_command", required=True)
    wl_add = wl_sub.add_parser("add")
    wl_add.add_argument("--artist", required=True)
    wl_add.add_argument("--max-price", type=float)
    wl_add.add_argument("--min-drop-pct", type=float, default=10.0)
    wl_add.add_argument("--note", default="")
    wl_sub.add_parser("list")
    wl_rm = wl_sub.add_parser("remove")
    wl_rm.add_argument("--artist", required=True)
    wl_scan = wl_sub.add_parser("scan")
    wl_scan.add_argument("--limit", type=int, default=1000)
    wl_digest = wl_sub.add_parser("digest", help="generate a Markdown, HTML, or JSON intelligence digest")
    wl_digest.add_argument("--format", choices=["md", "html", "json"], default="md")
    wl_digest.add_argument("--output")
    wl_digest.add_argument("--limit", type=int, default=1000)
    p_watch_list.set_defaults(func=cmd_watchlist)

    p_calc = sub.add_parser("calc", help="transparent transaction-cost and break-even calculators")
    calc_sub = p_calc.add_subparsers(dest="calc_command", required=True)
    calc_be = calc_sub.add_parser("breakeven", help="compute all-in acquisition cost and break-even resale")
    calc_be.add_argument("--price", type=float, required=True, help="hammer price or published ask in USD")
    calc_be.add_argument("--buyers-premium-pct", type=float, default=0.0)
    calc_be.add_argument("--tax-pct", type=float, default=0.0)
    calc_be.add_argument("--shipping", type=float, default=0.0)
    calc_be.add_argument("--conservation", type=float, default=0.0)
    calc_be.add_argument("--seller-commission-pct", type=float, default=0.0)
    calc_be.add_argument("--resale-misc", type=float, default=0.0)
    calc_be.add_argument("--holding-years", type=float, default=0.0)
    calc_be.add_argument("--annual-holding-cost", type=float, default=0.0)
    calc_be.add_argument("--target-resale", type=float)
    p_calc.set_defaults(func=cmd_calc)

    p_high = sub.add_parser(
        "high-end",
        help="explore high-end ($100k+), major ($500k+), blue-chip ($1M+), and trophy ($10M+) auction lots",
    )
    p_high.add_argument("--tier", choices=sorted(HIGH_END_TIERS), default="blue_chip")
    p_high.add_argument("--min-usd", type=float)
    p_high.add_argument("--max-usd", type=float)
    p_high.add_argument("--status", choices=["all", "active", "closed"], default="all")
    p_high.add_argument("--search", default="")
    p_high.add_argument("--limit", type=int, default=20)
    p_high.add_argument("--offline", action="store_true")
    p_high.set_defaults(func=cmd_high_end)

    p_port = sub.add_parser("portfolio", help="manage private collection holdings and mark-to-market summaries")
    port_sub = p_port.add_subparsers(dest="portfolio_command", required=True)
    p_add = port_sub.add_parser("add")
    p_add.add_argument("--artist", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--year", default="")
    p_add.add_argument("--medium", default="")
    p_add.add_argument("--acquisition-date", default="")
    p_add.add_argument("--cost", type=float)
    p_add.add_argument("--insurance", type=float)
    p_add.add_argument("--provenance-status", choices=list(ALLOWED_PROVENANCE_STATUS), default="unverified")
    p_add.add_argument("--source-url", default="")
    p_add.add_argument("--notes", default="")
    port_sub.add_parser("list")
    p_rm = port_sub.add_parser("remove")
    p_rm.add_argument("--key", required=True)
    port_sub.add_parser("summary")
    p_exp = port_sub.add_parser("export")
    p_exp.add_argument("--format", choices=["csv", "json"], default="csv")
    p_exp.add_argument("--output")
    p_port.set_defaults(func=cmd_portfolio)

    sub.add_parser("desktop", help="launch the zero-dependency Tkinter desktop interface").set_defaults(func=cmd_desktop)

    p_review = sub.add_parser("review")
    review_sub = p_review.add_subparsers(dest="review_command", required=True)
    add = review_sub.add_parser("add")
    add.add_argument("--run-id", required=True)
    add.add_argument("--decision", required=True)
    add.add_argument("--note")
    p_review.set_defaults(func=cmd_review)

    p_ledger = sub.add_parser("ledger", help="record or inspect rolling opportunity observations")
    ledger_sub = p_ledger.add_subparsers(dest="ledger_command", required=True)
    snapshot = ledger_sub.add_parser("snapshot", help="fetch and append a live listing snapshot")
    snapshot.add_argument("--limit", type=int, default=30)
    snapshot.add_argument("--include-high-end", action="store_true", help="also snapshot high-end auction lots")
    snapshot.add_argument("--tier", choices=sorted(HIGH_END_TIERS), default="blue_chip")
    snapshot.add_argument("--offline", action="store_true")
    listing = ledger_sub.add_parser("list", help="show newest ledger observations as JSON")
    listing.add_argument("--limit", type=int, default=100)
    ledger_stats = ledger_sub.add_parser("stats", help="summarize stored ledger observations")
    ledger_stats.add_argument("--limit", type=int, default=1000)
    ledger_changes = ledger_sub.add_parser("changes", help="show observation-over-observation price and flag deltas")
    ledger_changes.add_argument("--limit", type=int, default=1000)
    ledger_export = ledger_sub.add_parser("export", help="export filtered ledger observations as CSV or JSON")
    ledger_export.add_argument("--format", choices=["csv", "json"], default="csv")
    ledger_export.add_argument("--output")
    ledger_export.add_argument("--artist")
    ledger_export.add_argument("--anomaly")
    ledger_export.add_argument("--limit", type=int, default=1000)
    p_ledger.set_defaults(func=cmd_ledger)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
