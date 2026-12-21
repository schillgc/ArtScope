"""Pure formatting helpers shared by the ArtScope UI pages."""

from __future__ import annotations

from typing import Any

import pandas as pd

_RELATION_EDGES = {"RELATED_TO", "INFLUENCED"}


def usd(value: Any) -> str:
    """Format a USD amount for a metric card."""
    try:
        return f"${float(value):,.0f}"
    except (TypeError, ValueError):
        return "Unavailable"


def compact_usd(value: Any) -> str:
    """Short USD label for captions and dense UI."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return "Unavailable"
    for cutoff, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(amount) >= cutoff:
            return f"${amount / cutoff:,.1f}{suffix}"
    return f"${amount:,.0f}"


def text(value: Any, default: str = "—") -> str:
    """Return a display-safe string for optional pipeline values."""
    if value is None or value == "":
        return default
    return str(value)


def short_text(value: Any, limit: int = 160) -> str:
    """Truncate long prose for compact cards."""
    value = text(value, "")
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def signal_badge(signal_type: Any) -> str:
    """Return a named badge; the label also carries the meaning, not just color."""
    mapping = {
        "opportunity": ":green-badge[opportunity]",
        "watch": ":orange-badge[watch]",
        "avoid": ":red-badge[avoid]",
        "educational_only": ":blue-badge[educational_only]",
    }
    return mapping.get(str(signal_type), f":gray-badge[{text(signal_type, 'unknown')}]")


def confidence_badge(confidence: Any) -> str:
    """Return a named confidence badge."""
    mapping = {
        "high": ":green-badge[high confidence]",
        "medium": ":orange-badge[medium confidence]",
        "low": ":red-badge[low confidence]",
    }
    return mapping.get(str(confidence), f":gray-badge[{text(confidence, 'unknown')} confidence]")


def source_link(url: Any) -> str:
    """Render an HTTP source as a link and a local source as inline code."""
    value = text(url, "")
    if not value:
        return "—"
    if value.startswith(("https://", "http://")):
        return f"[{value}]({value})"
    return f"`{value}`"


def lots_frame(lots: Any) -> pd.DataFrame:
    """Build the comparable-lots table."""
    rows: list[dict[str, Any]] = []
    for lot in lots or []:
        if not isinstance(lot, dict):
            continue
        rows.append(
            {
                "Lot": text(lot.get("id")),
                "Artist": text(lot.get("artist")),
                "Title": text(lot.get("title")),
                "Medium": text(lot.get("medium")),
                "Year": text(lot.get("year")),
                "Estimate low": lot.get("estimate_low"),
                "Estimate high": lot.get("estimate_high"),
                "Hammer": lot.get("hammer"),
                "Sale date": text(lot.get("sale_date")),
                "Access": text(lot.get("access_status")),
                "Synthetic": "Yes" if lot.get("synthetic") else "No",
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "Lot",
            "Artist",
            "Title",
            "Medium",
            "Year",
            "Estimate low",
            "Estimate high",
            "Hammer",
            "Sale date",
            "Access",
            "Synthetic",
        ],
    )


def lot_chart_frame(lots: Any) -> pd.DataFrame:
    """Build the dataset for the estimate-versus-hammer chart."""
    rows: list[dict[str, Any]] = []
    for lot in lots or []:
        if not isinstance(lot, dict):
            continue
        low = lot.get("estimate_low")
        high = lot.get("estimate_high")
        hammer = lot.get("hammer")
        if low is None or high is None or hammer is None:
            continue
        try:
            midpoint = (float(low) + float(high)) / 2
            hammer_value = float(hammer)
        except (TypeError, ValueError):
            continue
        rows.append(
            {
                "Lot": text(lot.get("id")),
                "Estimate midpoint": midpoint,
                "Hammer": hammer_value,
            }
        )
    return pd.DataFrame(rows, columns=["Lot", "Estimate midpoint", "Hammer"])


def valuation_chart_frame(valuation: Any) -> pd.DataFrame:
    """Build a small bar dataset for the valuation range."""
    valuation = valuation if isinstance(valuation, dict) else {}
    rows: list[dict[str, Any]] = []
    for label, key in (("Low", "low_usd"), ("Point", "point_usd"), ("High", "high_usd")):
        value = valuation.get(key)
        if value is None:
            continue
        try:
            rows.append({"Measure": label, "USD": float(value)})
        except (TypeError, ValueError):
            continue
    return pd.DataFrame(rows, columns=["Measure", "USD"])


def evidence_rows(evidence: Any) -> pd.DataFrame:
    """Build a Markdown-capable evidence table for `st.table`."""
    rows: list[dict[str, str]] = []
    for item in evidence or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Claim": text(item.get("claim")),
                "Source": source_link(item.get("source_url")),
                "Retrieved": text(item.get("retrieved_at")),
                "Access": text(item.get("access_status")),
            }
        )
    return pd.DataFrame(rows, columns=["Claim", "Source", "Retrieved", "Access"])


def provenance_rows(chain: Any) -> pd.DataFrame:
    """Build the custody-chain table."""
    rows: list[dict[str, str]] = []
    for item in chain or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Year": text(item.get("year")),
                "Event": text(item.get("event")),
                "Party": text(item.get("party")),
                "Documented": "Yes" if item.get("documented") else "No",
                "Synthetic": "Yes" if item.get("synthetic") else "No",
                "Source": source_link(item.get("source_url")),
            }
        )
    return pd.DataFrame(
        rows,
        columns=["Year", "Event", "Party", "Documented", "Synthetic", "Source"],
    )


def discovery_frame(discoveries: Any) -> pd.DataFrame:
    """Build the adjacent-artist table."""
    rows: list[dict[str, str]] = []
    for item in discoveries or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Artist": text(item.get("artist")),
                "Tier": text(item.get("tier")),
                "Edge": text(item.get("edge")),
                "Art-historical argument": text(item.get("argument")),
            }
        )
    return pd.DataFrame(
        rows, columns=["Artist", "Tier", "Edge", "Art-historical argument"]
    )


def trace_frame(trace: Any) -> pd.DataFrame:
    """Summarize agent trace records in a readable table."""
    rows: list[dict[str, str]] = []
    for item in trace or []:
        if not isinstance(item, dict):
            continue
        details = " · ".join(
            f"{key.replace('_', ' ')}: {value}"
            for key, value in item.items()
            if key != "agent" and value is not None
        )
        rows.append({"Agent": text(item.get("agent")), "Result": details or "No detail"})
    return pd.DataFrame(rows, columns=["Agent", "Result"])


def node_frame(nodes: Any) -> pd.DataFrame:
    """Build the graph-node table."""
    rows: list[dict[str, Any]] = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        rows.append(
            {
                "ID": text(node.get("id")),
                "Type": text(node.get("type")),
                "Label": text(node.get("label")),
                "Movement": text(props.get("movement")),
                "Tier": props.get("tier"),
            }
        )
    return pd.DataFrame(rows, columns=["ID", "Type", "Label", "Movement", "Tier"])


def source_status_frame(sources: Any) -> pd.DataFrame:
    """Build the source-adapter status table."""
    rows: list[dict[str, str]] = []
    for item in sources or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Source": text(item.get("source")),
                "Status": text(item.get("status")),
                "Mode": text(item.get("mode")),
            }
        )
    return pd.DataFrame(rows, columns=["Source", "Status", "Mode"])


def extras_frame(extras: Any) -> pd.DataFrame:
    """Build the optional-dependency table."""
    rows: list[dict[str, str]] = []
    for item in extras or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Module": text(item.get("module")),
                "Extra": text(item.get("extra")),
                "Status": text(item.get("status")),
            }
        )
    return pd.DataFrame(rows, columns=["Module", "Extra", "Status"])


def public_frame(records: Any) -> pd.DataFrame:
    """Combine bundled public records into one readable table."""
    rows: list[dict[str, str]] = []
    records = records if isinstance(records, dict) else {}
    for kind in ("artworks", "objects", "entities"):
        for item in records.get(kind) or []:
            if not isinstance(item, dict):
                continue
            if kind == "entities":
                label = text(item.get("label") or item.get("artist"))
                detail = text(item.get("description"))
                period = " – ".join(
                    part[:4] for part in (
                        text(item.get("birth"), ""), text(item.get("death"), "")
                    ) if part
                )
            else:
                label = text(item.get("title") or item.get("record_id"))
                detail = text(item.get("medium") or item.get("classification"))
                period = text(
                    item.get("date_display") or item.get("object_date"), ""
                )
            rows.append(
                {
                    "Source": kind,
                    "Record": label,
                    "Date": period,
                    "Details": short_text(detail, 120),
                    "License": text(item.get("license")),
                    "URL": text(item.get("source_url")),
                }
            )
    return pd.DataFrame(
        rows, columns=["Source", "Record", "Date", "Details", "License", "URL"]
    )


def public_source_frame(sources: Any) -> pd.DataFrame:
    """Build the public-source catalog table for the Runs & sources page."""
    rows: list[dict[str, str]] = []
    for item in sources or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Source": text(item.get("label") or item.get("name")),
                "Records": text(item.get("records"), "0"),
                "License": text(item.get("license")),
                "Endpoint": text(item.get("url")),
            }
        )
    return pd.DataFrame(
        rows, columns=["Source", "Records", "License", "Endpoint"]
    )


def human_time(value: Any) -> str:
    """Make an ISO timestamp readable without losing its date ordering."""
    return text(value, "").replace("T", " ").removesuffix("Z")


def artist_picks_frame(artists: Any) -> pd.DataFrame:
    """Build the bundled-artist quick-pick table."""
    rows: list[dict[str, Any]] = []
    for artist in artists or []:
        if not isinstance(artist, dict):
            continue
        rows.append(
            {
                "Artist": text(artist.get("name")),
                "Movement": text(artist.get("movement")),
                "Tier": artist.get("tier"),
                "Exhibitions": artist.get("exhibitions"),
                "Tags": ", ".join(str(tag) for tag in (artist.get("tags") or [])),
            }
        )
    return pd.DataFrame(
        rows, columns=["Artist", "Movement", "Tier", "Exhibitions", "Tags"]
    )


def runs_frame(runs: Any) -> pd.DataFrame:
    """Build the saved-run index table."""
    rows: list[dict[str, Any]] = []
    for run in runs or []:
        if not isinstance(run, dict):
            continue
        rows.append(
            {
                "Run": text(run.get("run_id")),
                "Artist": text(run.get("artist")),
                "Signal": text(run.get("signal_type")),
                "Confidence": text(run.get("confidence")),
                "Point": compact_usd(run.get("point_usd")),
                "Generated": human_time(run.get("generated_at")),
                "Status": text(run.get("status")),
                "Artifacts": run.get("artifacts"),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "Run",
            "Artist",
            "Signal",
            "Confidence",
            "Point",
            "Generated",
            "Status",
            "Artifacts",
        ],
    )


def radar_frame(candidates: Any) -> pd.DataFrame:
    """Build the acquisition-radar table for quick scanning."""
    rows: list[dict[str, Any]] = []
    for item in candidates or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Rank": item.get("rank"),
                "Artist": text(item.get("artist")),
                "Score": item.get("score"),
                "Signal": text(item.get("signal_type")),
                "Target profile": text(item.get("target_profile")),
                "Illustrative low": item.get("budget_low_usd"),
                "Illustrative point": item.get("budget_point_usd"),
                "Illustrative high": item.get("budget_high_usd"),
                "Confidence": text(item.get("confidence")),
                "Price basis": text(item.get("price_basis")),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "Rank",
            "Artist",
            "Score",
            "Signal",
            "Target profile",
            "Illustrative low",
            "Illustrative point",
            "Illustrative high",
            "Confidence",
            "Price basis",
        ],
    )


def radar_score_spec(frame: pd.DataFrame) -> dict[str, Any]:
    """ECharts option showing radar candidates by score."""
    return {
        "grid": {"left": 120, "right": 24, "top": 24, "bottom": 24},
        "tooltip": {"trigger": "axis"},
        "dataset": {"source": frame},
        "xAxis": {"type": "value", "max": 100, "name": "Score"},
        "yAxis": {"type": "category", "inverse": True},
        "series": [
            {
                "name": "Score",
                "type": "bar",
                "encode": {"x": "Score", "y": "Artist"},
            }
        ],
    }


def roi_gap_label(value: Any) -> str:
    """Describe the ask-versus-benchmark gap without implying resale value."""
    try:
        gap = float(value)
    except (TypeError, ValueError):
        return "No live benchmark"
    direction = "below" if gap >= 0 else "above"
    return f"{abs(gap):.1f}% {direction} benchmark"


def live_listing_frame(listings: Any) -> pd.DataFrame:
    """Build the ranked live-opportunity table with ROI and purchase context."""
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(listings or [], start=1):
        if not isinstance(item, dict):
            continue
        roi = item.get("roi_signal") if isinstance(item.get("roi_signal"), dict) else {}
        benchmark = item.get("benchmark") if isinstance(item.get("benchmark"), dict) else {}
        rows.append(
            {
                "Rank": index,
                "Artist": text(item.get("artist")),
                "Title": short_text(item.get("title"), 60),
                "Type": text(item.get("art_type")),
                "Asking price": item.get("asking_price_usd"),
                "ROI score": roi.get("score"),
                "Ask vs benchmark": roi_gap_label(roi.get("gap_pct")),
                "Benchmark": short_text(roi.get("benchmark_kind"), 38),
                "Value score": item.get("value_score"),
                "Signal": text(item.get("signal_type")),
                "Purchase": short_text(item.get("where_to_purchase"), 70),
                "Why this score": short_text(item.get("why"), 190),
                "Retrieved": human_time(item.get("retrieved_at")),
                "Listing": text(item.get("source_url"), ""),
                "Evidence": len(item.get("evidence") or []),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "Rank",
            "Artist",
            "Title",
            "Type",
            "Asking price",
            "ROI score",
            "Ask vs benchmark",
            "Benchmark",
            "Value score",
            "Signal",
            "Purchase",
            "Why this score",
            "Retrieved",
            "Listing",
            "Evidence",
        ],
    )


def live_listing_chart_spec(
    frame: pd.DataFrame,
    score_column: str = "Value score",
    score_name: str = "Value score",
) -> dict[str, Any]:
    """ECharts option comparing live listing scores."""
    return {
        "grid": {"left": 150, "right": 36, "top": 24, "bottom": 24},
        "tooltip": {"trigger": "axis"},
        "dataset": {"source": frame[["Artist", score_column]]},
        "xAxis": {"type": "value", "max": 100, "name": score_name},
        "yAxis": {"type": "category", "inverse": True},
        "series": [
            {
                "name": score_name,
                "type": "bar",
                "encode": {"x": score_column, "y": "Artist"},
                "label": {"show": True, "position": "right", "formatter": "{c}"},
            }
        ],
    }


def roi_breakdown_frame(roi: Any) -> pd.DataFrame:
    """Show the exact component points behind an ROI research signal."""
    roi = roi if isinstance(roi, dict) else {}
    maxima = {
        "Comparable evidence": 40,
        "Benchmark gap": 30,
        "Listing quality": 20,
        "Freshness / transparency": 10,
    }
    keys = {
        "Comparable evidence": "evidence_points",
        "Benchmark gap": "gap_points",
        "Listing quality": "quality_points",
        "Freshness / transparency": "freshness_points",
    }
    rows: list[dict[str, Any]] = []
    for label, maximum in maxima.items():
        try:
            points = float(roi.get(keys[label], 0))
        except (TypeError, ValueError):
            points = 0.0
        rows.append({"Criterion": label, "Points": points, "Maximum": maximum})
    return pd.DataFrame(rows, columns=["Criterion", "Points", "Maximum"])


def benchmark_frame(benchmark: Any, roi: Any) -> pd.DataFrame:
    """Summarize the live comparable benchmark behind one listing."""
    benchmark = benchmark if isinstance(benchmark, dict) else {}
    roi = roi if isinstance(roi, dict) else {}
    realized = benchmark.get("median_realized_usd")
    estimate = benchmark.get("median_estimate_usd")
    rows: list[dict[str, str]] = [
        {"Measure": "Benchmark used", "Value": usd(roi.get("benchmark_usd"))},
        {"Measure": "Basis", "Value": text(roi.get("benchmark_kind"), "none")},
        {
            "Measure": "Comparable lots",
            "Value": text(
                benchmark.get("lot_count") or benchmark.get("estimate_count") or 0
            ),
        },
        {"Measure": "Median realized (with premium)", "Value": usd(realized)},
        {"Measure": "Median estimate midpoint", "Value": usd(estimate)},
        {"Measure": "Ask vs benchmark", "Value": roi_gap_label(roi.get("gap_pct"))},
        {"Measure": "ECB FX date", "Value": text(benchmark.get("fx_date"), "unavailable")},
        {"Measure": "Retrieved", "Value": human_time(benchmark.get("retrieved_at"))},
        {
            "Measure": "Auction dates",
            "Value": short_text(", ".join(benchmark.get("auction_dates") or []), 120),
        },
        {
            "Measure": "Comparable source",
            "Value": source_link((benchmark.get("source_urls") or [""])[0]),
        },
    ]
    return pd.DataFrame(rows, columns=["Measure", "Value"])


def purchase_frame(item: Any) -> pd.DataFrame:
    """Show where, when, and how to verify a live opportunity."""
    item = item if isinstance(item, dict) else {}
    how = [str(step) for step in (item.get("how_to_purchase") or [])]
    rows: list[dict[str, str]] = [
        {"Step": "Where", "Detail": text(item.get("where_to_purchase"), "not published")},
        {"Step": "When", "Detail": text(item.get("when_to_purchase"), "not published")},
        {"Step": "How", "Detail": "\n".join(f"- {step}" for step in how) or "not published"},
    ]
    return pd.DataFrame(rows, columns=["Step", "Detail"])


def live_source_frame(sources: Any) -> pd.DataFrame:
    """Build the live-source status table shown on the opportunity page."""
    rows: list[dict[str, str]] = []
    for item in sources or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Source": text(item.get("name")),
                "Role": text(item.get("role")),
                "Status": text(item.get("status")),
                "Retrieved": human_time(item.get("retrieved_at")),
                "URL": source_link(item.get("url")),
            }
        )
    return pd.DataFrame(rows, columns=["Source", "Role", "Status", "Retrieved", "URL"])


def score_breakdown_frame(breakdown: Any) -> pd.DataFrame:
    """Show the exact components that produced a research score."""
    maxima = {
        "Authority (0-35)": 35,
        "Catalogue detail (0-25)": 25,
        "Price accessibility (0-25)": 25,
        "Listing transparency (0-15)": 15,
    }
    rows: list[dict[str, Any]] = []
    for name, maximum in maxima.items():
        try:
            points = float((breakdown or {}).get(name, 0))
        except (TypeError, ValueError):
            points = 0.0
        rows.append({"Criterion": name, "Points": points, "Maximum": maximum})
    return pd.DataFrame(rows, columns=["Criterion", "Points", "Maximum"])


def source_catalog_frame(sources: Any) -> pd.DataFrame:
    """Readable public source catalog for the opportunities page."""
    rows: list[dict[str, str]] = []
    for item in sources or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Source": text(item.get("label") or item.get("name")),
                "Records": text(item.get("records"), "0"),
                "License": text(item.get("license")),
                "Use": text(item.get("endpoint") or item.get("url")),
            }
        )
    return pd.DataFrame(rows, columns=["Source", "Records", "License", "Use"])


def artifact_frame(manifest: Any) -> pd.DataFrame:
    """Build the hash-chained artifact table from a run manifest."""
    manifest = manifest if isinstance(manifest, dict) else {}
    rows: list[dict[str, str]] = []
    for item in manifest.get("artifacts") or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "File": text(item.get("file")),
                "SHA-256": short_text(item.get("sha256"), 16),
                "Chain": short_text(item.get("chain"), 16),
            }
        )
    return pd.DataFrame(rows, columns=["File", "SHA-256", "Chain"])


def lot_chart_spec(frame: pd.DataFrame) -> dict[str, Any]:
    """ECharts option for estimated midpoint versus realized hammer price."""
    return {
        "grid": {"left": 72, "right": 24, "top": 42, "bottom": 36},
        "legend": {"top": 0},
        "tooltip": {"trigger": "axis", "valueFormatter": "dollar"},
        "dataset": {"source": frame},
        "xAxis": {"type": "category"},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": [
            {
                "name": "Estimate midpoint",
                "type": "bar",
                "encode": {"x": "Lot", "y": "Estimate midpoint"},
            },
            {
                "name": "Hammer",
                "type": "bar",
                "encode": {"x": "Lot", "y": "Hammer"},
            },
        ],
    }


def valuation_chart_spec(frame: pd.DataFrame) -> dict[str, Any]:
    """ECharts option for the low/point/high valuation band."""
    return {
        "grid": {"left": 72, "right": 24, "top": 24, "bottom": 36},
        "tooltip": {"trigger": "axis", "valueFormatter": "dollar"},
        "dataset": {"source": frame},
        "xAxis": {"type": "category"},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
        "series": [
            {
                "name": "USD",
                "type": "bar",
                "encode": {"x": "Measure", "y": "USD"},
            }
        ],
    }


def graph_chart_payload(graph: Any) -> dict[str, Any]:
    """Prepare artist relationships for an ECharts force-directed graph."""
    graph = graph if isinstance(graph, dict) else {}
    nodes = [n for n in (graph.get("nodes") or []) if isinstance(n, dict)]
    edges = [e for e in (graph.get("edges") or []) if isinstance(e, dict)]
    artists = [n for n in nodes if n.get("type") == "Artist"]
    if not artists:
        return {"data": [], "links": [], "categories": []}

    by_id: dict[str, dict[str, Any]] = {}
    for node in artists:
        node_id = str(node.get("id") or "")
        if node_id:
            by_id[node_id] = node

    movements = sorted(
        {
            str((node.get("props") or {}).get("movement") or "Unclassified")
            for node in artists
        }
    )
    category_index = {movement: index for index, movement in enumerate(movements)}

    data: list[dict[str, Any]] = []
    for node in artists:
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        movement = str(props.get("movement") or "Unclassified")
        try:
            tier = int(props.get("tier") or 1)
        except (TypeError, ValueError):
            tier = 1
        data.append(
            {
                "id": str(node.get("id")),
                "name": text(node.get("label")),
                "category": category_index[movement],
                "symbolSize": 24 + min(tier, 5) * 5,
                "value": movement,
            }
        )

    links: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for edge in edges:
        edge_type = str(edge.get("type") or "")
        src = str(edge.get("src") or "")
        dst = str(edge.get("dst") or "")
        if edge_type not in _RELATION_EDGES or src not in by_id or dst not in by_id:
            continue
        key = (src, dst, edge_type)
        if key in seen:
            continue
        seen.add(key)
        links.append({"source": src, "target": dst, "value": edge_type})

    return {"data": data, "links": links, "categories": movements}


def graph_chart_spec(payload: dict[str, Any]) -> dict[str, Any]:
    """ECharts option for the artist relationship network."""
    return {
        "legend": [{"data": payload["categories"], "top": 0}],
        "tooltip": {},
        "series": [
            {
                "type": "graph",
                "layout": "force",
                "roam": True,
                "draggable": True,
                "label": {"show": True, "position": "right"},
                "lineStyle": {"color": "source", "curveness": 0.16, "opacity": 0.55},
                "force": {"repulsion": 260, "edgeLength": [90, 180]},
                "data": payload["data"],
                "links": payload["links"],
                "categories": [{"name": name} for name in payload["categories"]],
            }
        ],
    }
