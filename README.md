# US FDA 510(k), PMA & Drugs@FDA Approvals Starter (CLI + Daily Index + n8n)

Zero-dependency Python 3 CLI, daily auto-updating FDA decisions index ([`LIVE-FDA-APPROVALS.md`](LIVE-FDA-APPROVALS.md)), and ready-to-import 5-node **n8n** workflow template for monitoring **US FDA 510(k) medical device clearances**, **Class III PMA approvals**, and **Drugs@FDA NDA/BLA/ANDA drug approvals** directly from official **openFDA REST APIs**.

## What Is Included
- **[`LIVE-FDA-APPROVALS.md`](LIVE-FDA-APPROVALS.md)**: Refreshed automatically every day at `07:55 UTC` via GitHub Actions with balanced recent 510(k), PMA, and Drugs@FDA approvals, review-cycle durations, approval letter PDF links, and SHA-256 diff hashes.
- **`fetch_fda_approvals.py`**: Pure Python 3 standard-library CLI (zero `pip install`) unifying `device/510k`, `device/pma`, and `drug/drugsfda` into one rectangular schema with priority signals (`NOVEL_ORIG_APPROVAL`, `PRIORITY_OR_EXPEDITED`, `NEW_MOLECULAR_ENTITY`, `CLASS_III_DEVICE`, `AI_OR_INNOVATION`).
- **`update_index.py`**: Reproducible daily snapshot builder powering `LIVE-FDA-APPROVALS.md`.
- **`n8n-fda-approvals-alert.json`**: 5-node n8n workflow (`Daily Trigger -> Apify FDA Approvals Diff -> IF priority == "HIGH" -> Format Alert -> Slack / Webhook POST`).
- **Hosted Cloud Actor (128 MB, zero proxy cost, MCP/n8n ready)**: [apify.com/zhengheee/fda-approvals-clearances-diff](https://apify.com/zhengheee/fda-approvals-clearances-diff)

## Quickstart (CLI)

Requires Python 3.10+ with zero external packages:

```bash
python fetch_fda_approvals.py --days 60 --limit 30
```

Filter for newly cleared 510(k) and original PMA medical devices in JSON:

```bash
python fetch_fda_approvals.py --pathways 510K,PMA --originals-only --days 30 --limit 25 --json
```

### CLI Options
| Flag | Default | Description |
| --- | --- | --- |
| `--pathways` | `510K,PMA,DRUGS_FDA` | Comma-separated openFDA pathways to query. |
| `--days` | `60` | Decision date lookback window in calendar days (`1` to `365`). |
| `--query` | `""` | Optional keyword filter across product, generic name, specialty, sponsor, and summary. |
| `--applicant` | `""` | Optional company/sponsor substring filter. |
| `--originals-only` | `false` | Exclude PMA and Drugs@FDA supplements. |
| `--limit` | `30` | Maximum total deduplicated records (`1` to `200`). |
| `--json` | `false` | Emit structured JSON instead of a Markdown brief. |
| `--out` | `""` | Write output to a file path instead of stdout. |

## Sample JSON Output

```json
{
  "record_id": "DRUGS_FDA:BLA761328:SUPPL-23",
  "pathway": "DRUGS_FDA",
  "application_number": "BLA761328",
  "submission_id": "SUPPL-23",
  "priority": "HIGH",
  "signal_flags": ["SUPPLEMENTAL_APPROVAL", "AI_OR_INNOVATION"],
  "product_name": "BEYFORTUS",
  "generic_name": "NIRSEVIMAB",
  "applicant_sponsor": "ASTRAZENECA AB",
  "decision_status": "Approved (AP)",
  "decision_date": "2026-12-14",
  "official_url": "https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo=761328",
  "letter_pdf_url": "https://www.accessdata.fda.gov/drugsatfda_docs/appletter/2026/761328Orig1s023ltr.pdf",
  "snapshot_sha256": "6c94d2..."
}
```

## n8n Workflow Import Guide

1. In n8n, open **Workflows -> Import from File** and upload `n8n-fda-approvals-alert.json`.
2. Add two n8n environment variables:
   - `APIFY_API_TOKEN`: Your Apify API token for calling [apify.com/zhengheee/fda-approvals-clearances-diff](https://apify.com/zhengheee/fda-approvals-clearances-diff).
   - `ALERT_WEBHOOK_URL`: Your Slack Incoming Webhook, Microsoft Teams, Discord, or CRM webhook URL.
3. Optional: edit `pathways`, `applicant`, `specialties`, or `onlyOriginalApprovals` inside the HTTP Request node.
4. Click **Test Workflow** to verify `HIGH` priority FDA decisions deliver cleanly, then enable **Active**.

## Data Source & Compliance
- Queries exclusively official public U.S. FDA openFDA REST endpoints (`api.fda.gov`, public domain U.S. government works under 17 U.S.C. § 105). No API key, login, or proxy required.
- Not affiliated with or endorsed by the FDA; regulatory intelligence aid, not medical advice.

## Hosted Cloud Monitor & Life-Sciences Watchlists
- **Hosted Apify Actor**: [apify.com/zhengheee/fda-approvals-clearances-diff](https://apify.com/zhengheee/fda-approvals-clearances-diff)
- **Custom MedTech & Biotech Competitor Watchlists**: [pastlight.dev](https://pastlight.dev/)
