"""Zero-dependency desktop shell for ArtScope built with stdlib ``tkinter``.

Provides native offline/online access to:
* Artist research pipeline (valuation, provenance, art history, evidence)
* Export of briefs to Markdown, self-contained HTML, or JSON
* Opportunity ledger browser, summary stats, and observation deltas
* Artist watchlist management and anomaly/price-drop alert scanning
* Evidence bundle SHA-256 hash-chain verification

Runs with the Python standard library only; no Qt or extra packages needed.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from artscope.agents.orchestrator import run_pipeline
from artscope.config import Config, load_config
from artscope.db import Database
from artscope.evidence import verify_bundle
from artscope.ledger import diff_observations, export_csv, export_json, summarize_ledger
from artscope.report import render_html, render_markdown
from artscope.watchlist import add_watch, remove_watch, scan_alerts


def format_ledger_summary(config: Config | None = None, limit: int = 500) -> str:
    """Pure text helper shared by the desktop UI and headless unit tests."""
    cfg = config or load_config()
    if not cfg.db_path.is_file():
        return "Ledger database not created yet. Run `artscope init` or `artscope ledger snapshot`."
    db = Database(cfg.db_path)
    try:
        rows = db.list_ledger_observations(limit=limit)
    finally:
        db.close()
    stats = summarize_ledger(rows)
    changes = diff_observations(rows)
    lines = [
        f"Observations: {stats['total_observations']}  |  Unique works: {stats['unique_opportunities']}  |  Changes: {stats['detected_changes']}",
        f"With ask: {stats['with_asking_price']}  |  With estimate band: {stats['with_estimate_band']}  |  Price drops: {stats['price_drops']}",
        "",
        "Recent observations:",
    ]
    if not rows:
        lines.append("  (none)")
    for row in rows[:25]:
        ask = row.get("asking_price_usd")
        price = f"${float(ask):,.0f}" if ask is not None else "Not published"
        flags = ", ".join(row.get("anomaly_flags") or []) or "no flags"
        lines.append(f"  - {row.get('observed_at')} | {row.get('artist')} — {row.get('title')} | {price} | {flags}")
    if changes:
        lines.append("")
        lines.append("Detected changes:")
        for item in changes[:15]:
            lines.append(
                f"  - {item['artist']} — {item['title']} "
                f"({item['previous_observed_at']} -> {item['observed_at']}): "
                f"delta={item['asking_delta_usd']} USD ({item['asking_delta_pct']}%)"
            )
    return "\n".join(lines)


def format_watchlist_report(config: Config | None = None) -> str:
    """Pure text helper summarizing watchlist entries and current alerts."""
    cfg = config or load_config()
    if not cfg.db_path.is_file():
        return "Watchlist database not created yet."
    db = Database(cfg.db_path)
    try:
        entries = db.list_watchlist()
        report = scan_alerts(db)
    finally:
        db.close()
    lines = [f"Watchlist entries: {len(entries)}"]
    for entry in entries:
        cap = f"${entry['max_price_usd']:,.0f}" if entry.get("max_price_usd") is not None else "any"
        lines.append(f"  - {entry['artist']} (max={cap}, drop>={entry['min_drop_pct']}%) {entry.get('note', '')}")
    lines.append("")
    lines.append(f"Alerts ({len(report['alerts'])}):")
    if not report["alerts"]:
        lines.append("  (no active alerts)")
    for alert in report["alerts"]:
        lines.append(f"  - [{alert['kind']}] {alert['artist']} — {alert['title']}: {alert['detail']}")
    return "\n".join(lines)


def launch_desktop() -> int:
    """Launch the native Tkinter desktop interface."""
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, scrolledtext, ttk
    except ImportError as exc:
        raise RuntimeError("tkinter is not available in this Python build") from exc

    config = load_config().ensure()
    last_brief: dict[str, Any] = {"brief": None}

    root = tk.Tk()
    root.title("ArtScope — Art Market Intelligence")
    root.geometry("1040x720")

    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=10, pady=10)

    # -- Tab 1: Research ---------------------------------------------------
    research_frame = ttk.Frame(notebook, padding=10)
    notebook.add(research_frame, text="Research Brief")

    controls = ttk.Frame(research_frame)
    controls.pack(fill="x", pady=(0, 8))
    ttk.Label(controls, text="Artist:").pack(side="left")
    artist_var = tk.StringVar(value="Hilma af Klint")
    ttk.Entry(controls, textvariable=artist_var, width=32).pack(side="left", padx=6)
    offline_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(controls, text="Offline only", variable=offline_var).pack(side="left", padx=6)
    status_var = tk.StringVar(value="Ready.")
    brief_box = scrolledtext.ScrolledText(research_frame, wrap="word")

    def _run_research() -> None:
        artist = artist_var.get().strip()
        if not artist:
            messagebox.showwarning("ArtScope", "Enter an artist name first.")
            return
        status_var.set(f"Running research pipeline for {artist}...")

        def worker() -> None:
            cfg = load_config().ensure()
            if offline_var.get():
                cfg.enable_network = False
            brief, run_id = run_pipeline(cfg, {"artist": artist, "window_months": 24, "limit": 50})
            last_brief["brief"] = brief
            rendered = render_markdown(brief) + f"\n\nrun_id: {run_id}\n"

            def done() -> None:
                brief_box.delete("1.0", "end")
                brief_box.insert("1.0", rendered)
                status_var.set(f"Completed run {run_id}.")

            root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _export_brief(fmt: str) -> None:
        brief = last_brief.get("brief")
        if brief is None:
            messagebox.showinfo("ArtScope", "Run a research brief first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=f".{fmt}", filetypes=[(fmt.upper(), f"*.{fmt}")])
        if not path:
            return
        if fmt == "html":
            content = render_html(brief)
        elif fmt == "json":
            content = json.dumps(brief.to_dict(), indent=2, default=str)
        else:
            content = render_markdown(brief)
        Path(path).write_text(content, encoding="utf-8")
        status_var.set(f"Exported {fmt.upper()} brief to {path}.")

    ttk.Button(controls, text="Run Brief", command=_run_research).pack(side="left", padx=4)
    ttk.Button(controls, text="Export MD", command=lambda: _export_brief("md")).pack(side="left", padx=2)
    ttk.Button(controls, text="Export HTML", command=lambda: _export_brief("html")).pack(side="left", padx=2)
    ttk.Button(controls, text="Export JSON", command=lambda: _export_brief("json")).pack(side="left", padx=2)
    brief_box.pack(fill="both", expand=True)

    # -- Tab 2: Opportunity Ledger ----------------------------------------
    ledger_frame = ttk.Frame(notebook, padding=10)
    notebook.add(ledger_frame, text="Opportunity Ledger")
    ledger_btns = ttk.Frame(ledger_frame)
    ledger_btns.pack(fill="x", pady=(0, 8))
    ledger_box = scrolledtext.ScrolledText(ledger_frame, wrap="word")

    def _refresh_ledger() -> None:
        ledger_box.delete("1.0", "end")
        ledger_box.insert("1.0", format_ledger_summary(config))

    def _export_ledger(fmt: str) -> None:
        db = Database(config.db_path)
        try:
            rows = db.list_ledger_observations(limit=1000)
        finally:
            db.close()
        path = filedialog.asksaveasfilename(defaultextension=f".{fmt}", filetypes=[(fmt.upper(), f"*.{fmt}")])
        if not path:
            return
        content = export_csv(rows) if fmt == "csv" else export_json(rows)
        Path(path).write_text(content, encoding="utf-8")
        status_var.set(f"Exported ledger {fmt.upper()} to {path}.")

    ttk.Button(ledger_btns, text="Refresh", command=_refresh_ledger).pack(side="left", padx=4)
    ttk.Button(ledger_btns, text="Export CSV", command=lambda: _export_ledger("csv")).pack(side="left", padx=2)
    ttk.Button(ledger_btns, text="Export JSON", command=lambda: _export_ledger("json")).pack(side="left", padx=2)
    ledger_box.pack(fill="both", expand=True)
    _refresh_ledger()

    # -- Tab 3: Watchlist & Alerts ----------------------------------------
    watch_frame = ttk.Frame(notebook, padding=10)
    notebook.add(watch_frame, text="Watchlist & Alerts")
    watch_controls = ttk.Frame(watch_frame)
    watch_controls.pack(fill="x", pady=(0, 8))
    watch_artist_var = tk.StringVar()
    watch_max_var = tk.StringVar()
    watch_drop_var = tk.StringVar(value="10")
    ttk.Label(watch_controls, text="Artist:").pack(side="left")
    ttk.Entry(watch_controls, textvariable=watch_artist_var, width=22).pack(side="left", padx=4)
    ttk.Label(watch_controls, text="Max USD:").pack(side="left")
    ttk.Entry(watch_controls, textvariable=watch_max_var, width=10).pack(side="left", padx=4)
    ttk.Label(watch_controls, text="Drop %:").pack(side="left")
    ttk.Entry(watch_controls, textvariable=watch_drop_var, width=6).pack(side="left", padx=4)
    watch_box = scrolledtext.ScrolledText(watch_frame, wrap="word")

    def _refresh_watch() -> None:
        watch_box.delete("1.0", "end")
        watch_box.insert("1.0", format_watchlist_report(config))

    def _add_watch() -> None:
        name = watch_artist_var.get().strip()
        if not name:
            return
        max_val = float(watch_max_var.get()) if watch_max_var.get().strip() else None
        drop_val = float(watch_drop_var.get() or 10.0)
        db = Database(config.db_path)
        try:
            add_watch(db, name, max_price_usd=max_val, min_drop_pct=drop_val)
        except ValueError as exc:
            messagebox.showerror("ArtScope", str(exc))
        finally:
            db.close()
        _refresh_watch()

    def _remove_watch() -> None:
        name = watch_artist_var.get().strip()
        if not name:
            return
        db = Database(config.db_path)
        try:
            remove_watch(db, name)
        finally:
            db.close()
        _refresh_watch()

    ttk.Button(watch_controls, text="Add / Update", command=_add_watch).pack(side="left", padx=4)
    ttk.Button(watch_controls, text="Remove", command=_remove_watch).pack(side="left", padx=2)
    ttk.Button(watch_controls, text="Scan Alerts", command=_refresh_watch).pack(side="left", padx=2)
    watch_box.pack(fill="both", expand=True)
    _refresh_watch()

    # -- Tab 4: Bundle Integrity ------------------------------------------
    verify_frame = ttk.Frame(notebook, padding=10)
    notebook.add(verify_frame, text="Bundle Verify")
    verify_controls = ttk.Frame(verify_frame)
    verify_controls.pack(fill="x", pady=(0, 8))
    run_id_var = tk.StringVar()
    ttk.Label(verify_controls, text="Run ID:").pack(side="left")
    ttk.Entry(verify_controls, textvariable=run_id_var, width=28).pack(side="left", padx=6)
    verify_box = scrolledtext.ScrolledText(verify_frame, wrap="word")

    def _verify_run() -> None:
        run_id = run_id_var.get().strip()
        if not run_id:
            return
        result = verify_bundle(config.runs_dir / run_id)
        verify_box.delete("1.0", "end")
        verify_box.insert("1.0", json.dumps(result, indent=2))

    ttk.Button(verify_controls, text="Verify Hash Chain", command=_verify_run).pack(side="left", padx=4)
    verify_box.pack(fill="both", expand=True)

    status_bar = ttk.Label(root, textvariable=status_var, relief="sunken", anchor="w", padding=(8, 4))
    status_bar.pack(fill="x", side="bottom")
    root.mainloop()
    return 0
