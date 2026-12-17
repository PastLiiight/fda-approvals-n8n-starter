from __future__ import annotations

import argparse
import pathlib
import sys

from fetch_fda_approvals import (
    APIFY_ACTOR_URL,
    PASTLIGHT_URL,
    escape_md,
    fetch_approvals,
)


def render_live_index(records: list[dict], summary: dict) -> str:
    avg_rd = f"{summary['avg_device_review_days']} days" if summary["avg_device_review_days"] is not None else "n/a"
    lines = [
        "# Live US FDA 510(k), PMA & Drugs@FDA Approvals Index",
        "",
        "Auto-updated daily snapshot of recent US **FDA 510(k) medical device clearances**, **Class III PMA approvals**, and **Drugs@FDA NDA/BLA/ANDA approvals** directly from official **openFDA REST APIs**.",
        "",
        f"- **Updated (UTC):** `{summary['queried_at_utc']}`",
        f"- **Lookback Window:** Last `{summary['days_back']}` days across `510K`, `PMA`, and `DRUGS_FDA`",
        f"- **Tracked Decisions:** `{summary['returned_records']}` (`{summary['device_510k_count']}` 510(k) | `{summary['device_pma_count']}` PMA | `{summary['drugs_fda_count']}` Drugs@FDA | `{summary['high_priority_count']}` HIGH priority)",
        f"- **Avg. Device Review Cycle:** `{avg_rd}`",
        f"- **Hosted Apify Actor (128 MB, Pay-Per-Result, n8n/MCP ready):** [apify.com/zhengheee/fda-approvals-clearances-diff]({APIFY_ACTOR_URL})",
        f"- **Custom MedTech & Pharma Regulatory Watchlists:** [pastlight.dev]({PASTLIGHT_URL})",
        "",
        "## Latest FDA Clearances & Drug Approvals",
        "",
        "| Decision Date | Pathway | Priority | App # | Product / Device | Applicant / Sponsor | Specialty / Class | Review Days | Signals | SHA-256 | FDA |",
        "| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- | --- |",
    ]

    for r in records:
        rd = f"{r['review_days']}d" if r["review_days"] is not None else "--"
        sigs = ", ".join(r["signal_flags"][:2]) if r["signal_flags"] else "-"
        sha_short = r["snapshot_sha256"][:12]
        lines.append(
            f"| {r['decision_date']} | `{r['pathway']}` | **{r['priority']}** | `{r['application_number']}` | "
            f"{escape_md(r['product_name'])} | {escape_md(r['applicant_sponsor'])} | "
            f"{escape_md(r['specialty_or_class'] or '--')} | {rd} | `{escape_md(sigs)}` | `{sha_short}` | [View]({r['official_url']}) |"
        )

    lines.extend(["", "## Highlighted High-Priority FDA Decisions (Top 10)", ""])
    high_rows = [r for r in records if r["priority"] == "HIGH"] or records
    for r in high_rows[:10]:
        note = escape_md(r["summary_text"] or r["review_track"] or r["decision_status"] or "")
        if len(note) > 200:
            note = note[:197] + "..."
        pdf_bit = f" | [Letter PDF]({r['letter_pdf_url']})" if r.get("letter_pdf_url") else ""
        lines.append(
            f"- **[{r['pathway']}] {escape_md(r['product_name'])}** (`{r['application_number']}`, {escape_md(r['applicant_sponsor'])}, `{r['decision_date']}`): "
            f"{note} [FDA Record]({r['official_url']}){pdf_bit}"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            f"Automate daily MedTech/Biotech approval alerts via the hosted Apify Actor at [{APIFY_ACTOR_URL}]({APIFY_ACTOR_URL}) or import `n8n-fda-approvals-alert.json` into n8n. For private life-sciences regulatory pipelines, visit [{PASTLIGHT_URL}]({PASTLIGHT_URL}).",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="update_index.py")
    parser.add_argument("--output", default="LIVE-FDA-APPROVALS.md")
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=20.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    try:
        records, summary = fetch_approvals(
            pathways=["510K", "PMA", "DRUGS_FDA"],
            days_back=args.days,
            limit=args.limit,
            timeout=args.timeout,
        )
    except Exception as exc:
        print(f"error: failed to fetch openFDA approvals: {exc}", file=sys.stderr)
        return 1

    if not records:
        print("error: openFDA returned zero approval records", file=sys.stderr)
        return 1

    rendered = render_live_index(records, summary)
    output_path = pathlib.Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    previous = output_path.read_text(encoding="utf-8") if output_path.exists() else ""
    if rendered != previous:
        output_path.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"updated {output_path} ({len(records)} FDA decisions)")
    else:
        print(f"unchanged {output_path} ({len(records)} FDA decisions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
