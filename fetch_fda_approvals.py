from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

OPENFDA_510K_URL = "https://api.fda.gov/device/510k.json"
OPENFDA_PMA_URL = "https://api.fda.gov/device/pma.json"
OPENFDA_DRUGSFDA_URL = "https://api.fda.gov/drug/drugsfda.json"
USER_AGENT = "PastLight-FDAApprovalsStarter/1.0 (+https://pastlight.dev/)"
APIFY_ACTOR_URL = "https://apify.com/zhengheee/fda-approvals-clearances-diff"
PASTLIGHT_URL = "https://pastlight.dev/"

PRIORITY_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}


def clean_text(val: object) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip()


def normalize_iso_date(raw: object) -> str | None:
    text = clean_text(raw)
    if not text:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    if re.match(r"^\d{8}$", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def compute_review_days(received_str: str | None, decision_str: str | None) -> int | None:
    r = normalize_iso_date(received_str)
    d = normalize_iso_date(decision_str)
    if not r or not d or not re.match(r"^\d{4}-\d{2}-\d{2}$", r) or not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
        return None
    try:
        r_dt = datetime.date.fromisoformat(r)
        d_dt = datetime.date.fromisoformat(d)
    except ValueError:
        return None
    delta = (d_dt - r_dt).days
    return delta if delta >= 0 else None


def compute_snapshot_sha256(record: dict) -> str:
    canonical = {
        "record_id": record["record_id"],
        "pathway": record["pathway"],
        "application_number": record["application_number"],
        "submission_id": record["submission_id"],
        "product_name": record["product_name"],
        "applicant_sponsor": record["applicant_sponsor"],
        "specialty_or_class": record["specialty_or_class"],
        "decision_status": record["decision_status"],
        "decision_date": record["decision_date"],
        "review_track": record["review_track"],
        "official_url": record["official_url"],
    }
    payload = json.dumps(canonical, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def classify_record(record: dict) -> tuple[str, list[str]]:
    flags: list[str] = []
    hay = f"{record['product_name']} {record.get('generic_name') or ''} {record.get('summary_text') or ''} {record.get('specialty_or_class') or ''}"

    if record["pathway"] == "510K":
        flags.append("CLASS_II_510K")
    elif record["pathway"] == "PMA":
        flags.append("CLASS_III_DEVICE")
        flags.append("SUPPLEMENTAL_APPROVAL" if record["is_supplement"] else "NOVEL_ORIG_APPROVAL")
    elif record["pathway"] == "DRUGS_FDA":
        if record["application_number"].startswith("ANDA"):
            flags.append("GENERIC_ANDA_APPROVAL")
        flags.append("SUPPLEMENTAL_APPROVAL" if record["is_supplement"] else "NOVEL_ORIG_APPROVAL")
        if re.search(r"New Molecular Entity|Type 1", record.get("review_track") or "", flags=re.IGNORECASE):
            flags.append("NEW_MOLECULAR_ENTITY")

    if re.search(r"PRIORITY|EXPEDITED|BREAKTHROUGH", record.get("review_track") or "", flags=re.IGNORECASE):
        flags.append("PRIORITY_OR_EXPEDITED")

    if re.search(
        r"\b(ai|artificial intelligence|machine learning|software|cad|algorithm|digital|robotic|surgical system|implant|monoclonal|gene therapy)\b",
        hay,
        flags=re.IGNORECASE,
    ):
        flags.append("AI_OR_INNOVATION")

    priority = "LOW"
    if any(
        f in flags
        for f in ("NOVEL_ORIG_APPROVAL", "PRIORITY_OR_EXPEDITED", "NEW_MOLECULAR_ENTITY", "CLASS_III_DEVICE", "AI_OR_INNOVATION")
    ):
        priority = "HIGH"
    elif (
        "CLASS_II_510K" in flags
        or "GENERIC_ANDA_APPROVAL" in flags
        or re.search(r"Efficacy", record.get("review_track") or "", flags=re.IGNORECASE)
    ):
        priority = "MEDIUM"

    return priority, flags


def normalize_510k(item: dict) -> dict | None:
    k_num = clean_text(item.get("k_number"))
    decision_date = normalize_iso_date(item.get("decision_date"))
    if not k_num or not decision_date:
        return None
    openfda = item.get("openfda") or {}
    clearance_type = clean_text(item.get("clearance_type")) or "510(k)"
    expedited = clean_text(item.get("expedited_review_flag")).upper() == "Y"
    date_received = normalize_iso_date(item.get("date_received"))
    rec = {
        "record_id": f"510K:{k_num}",
        "pathway": "510K",
        "application_number": k_num,
        "submission_id": None,
        "is_supplement": False,
        "priority": "MEDIUM",
        "signal_flags": [],
        "product_name": clean_text(item.get("device_name") or openfda.get("device_name")) or k_num,
        "generic_name": clean_text(openfda.get("device_name")) or None,
        "applicant_sponsor": clean_text(item.get("applicant")) or "UNKNOWN APPLICANT",
        "contact_name": clean_text(item.get("contact")) or None,
        "country_code": clean_text(item.get("country_code")).upper() or None,
        "state": clean_text(item.get("state")).upper() or None,
        "city": clean_text(item.get("city")) or None,
        "specialty_or_class": clean_text(item.get("advisory_committee_description") or openfda.get("medical_specialty_description")) or None,
        "product_code": clean_text(item.get("product_code")) or None,
        "device_class": clean_text(openfda.get("device_class")) or None,
        "decision_status": clean_text(item.get("decision_description") or item.get("decision_code")) or "Cleared",
        "review_track": f"{clearance_type} (Expedited)" if expedited else clearance_type,
        "date_received": date_received,
        "decision_date": decision_date,
        "review_days": compute_review_days(date_received, decision_date),
        "summary_text": f"510(k) {clean_text(item.get('statement_or_summary'))} ({clearance_type})" if clean_text(item.get("statement_or_summary")) else None,
        "official_url": f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={urllib.parse.quote(k_num, safe='')}",
        "letter_pdf_url": None,
    }
    rec["priority"], rec["signal_flags"] = classify_record(rec)
    rec["snapshot_sha256"] = compute_snapshot_sha256(rec)
    return rec


def normalize_pma(item: dict) -> dict | None:
    pma_num = clean_text(item.get("pma_number"))
    decision_date = normalize_iso_date(item.get("decision_date"))
    if not pma_num or not decision_date:
        return None
    supp_num = clean_text(item.get("supplement_number")) or None
    is_supp = bool(supp_num)
    openfda = item.get("openfda") or {}
    expedited = clean_text(item.get("expedited_review_flag")).upper() == "Y"
    base_track = clean_text(item.get("supplement_type")) or ("PMA Supplement" if is_supp else "Original PMA")
    date_received = normalize_iso_date(item.get("date_received"))
    pma_link = f"{pma_num}{supp_num}" if supp_num else pma_num
    spec = clean_text(item.get("advisory_committee_description"))
    if not spec:
        of_spec = clean_text(openfda.get("medical_specialty_description"))
        spec = of_spec if of_spec and of_spec.lower() != "unknown" else ""
    rec = {
        "record_id": f"PMA:{pma_link}",
        "pathway": "PMA",
        "application_number": pma_num,
        "submission_id": supp_num,
        "is_supplement": is_supp,
        "priority": "HIGH",
        "signal_flags": [],
        "product_name": clean_text(item.get("trade_name") or item.get("generic_name") or openfda.get("device_name")) or pma_num,
        "generic_name": clean_text(item.get("generic_name") or openfda.get("device_name")) or None,
        "applicant_sponsor": clean_text(item.get("applicant")) or "UNKNOWN APPLICANT",
        "contact_name": None,
        "country_code": "US" if clean_text(item.get("state")) else None,
        "state": clean_text(item.get("state")).upper() or None,
        "city": clean_text(item.get("city")) or None,
        "specialty_or_class": spec or None,
        "product_code": clean_text(item.get("product_code")) or None,
        "device_class": clean_text(openfda.get("device_class")) or "3",
        "decision_status": clean_text(item.get("decision_code")) or "APPR",
        "review_track": f"{base_track} (Expedited)" if expedited else base_track,
        "date_received": date_received,
        "decision_date": decision_date,
        "review_days": compute_review_days(date_received, decision_date),
        "summary_text": clean_text(item.get("ao_statement") or item.get("supplement_reason")) or None,
        "official_url": f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpma/pma.cfm?id={urllib.parse.quote(pma_link, safe='')}",
        "letter_pdf_url": None,
    }
    rec["priority"], rec["signal_flags"] = classify_record(rec)
    rec["snapshot_sha256"] = compute_snapshot_sha256(rec)
    return rec


def normalize_drugs_fda(item: dict) -> dict | None:
    app_num = clean_text(item.get("application_number"))
    if not app_num:
        return None
    subs = [
        s
        for s in (item.get("submissions") or [])
        if isinstance(s, dict)
        and clean_text(s.get("submission_status")).upper() == "AP"
        and normalize_iso_date(s.get("submission_status_date"))
    ]
    if not subs:
        return None
    subs.sort(key=lambda s: normalize_iso_date(s.get("submission_status_date")) or "", reverse=True)
    latest = subs[0]

    decision_date = normalize_iso_date(latest.get("submission_status_date")) or ""
    sub_type = clean_text(latest.get("submission_type")).upper() or "ORIG"
    sub_num = clean_text(latest.get("submission_number"))
    sub_id = f"{sub_type}-{sub_num}" if sub_num else sub_type
    is_supp = sub_type != "ORIG"

    openfda = item.get("openfda") or {}
    products = item.get("products") or []
    first_prod = products[0] if products and isinstance(products[0], dict) else {}
    brand_list = openfda.get("brand_name") or []
    generic_list = openfda.get("generic_name") or []
    brand_name = clean_text((brand_list[0] if brand_list else "") or first_prod.get("brand_name")) or app_num
    active_names = [clean_text(ai.get("name")) for ai in (first_prod.get("active_ingredients") or []) if isinstance(ai, dict) and clean_text(ai.get("name"))]
    generic_name = clean_text(generic_list[0] if generic_list else "") or (" / ".join(active_names) if active_names else None)

    epc_list = openfda.get("pharm_class_epc") or []
    moa_list = openfda.get("pharm_class_moa") or []
    pharm_class = clean_text((epc_list[0] if epc_list else "") or (moa_list[0] if moa_list else "")) or None

    rev_pr = clean_text(latest.get("review_priority"))
    cls_desc = clean_text(latest.get("submission_class_code_description") or latest.get("submission_class_code"))
    track = " - ".join(p for p in (rev_pr, cls_desc) if p) or sub_type

    letter_url = None
    for doc in latest.get("application_docs") or []:
        if isinstance(doc, dict) and re.search(r"letter", clean_text(doc.get("type")), flags=re.IGNORECASE) and clean_text(doc.get("url")):
            letter_url = re.sub(r"^http://", "https://", clean_text(doc.get("url")), flags=re.IGNORECASE)
            break

    num_digits = re.sub(r"\D", "", app_num)
    official_url = (
        f"https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo={num_digits}"
        if num_digits
        else "https://www.accessdata.fda.gov/scripts/cder/daf/"
    )
    mfr_list = openfda.get("manufacturer_name") or []

    rec = {
        "record_id": f"DRUGS_FDA:{app_num}:{sub_id}",
        "pathway": "DRUGS_FDA",
        "application_number": app_num,
        "submission_id": sub_id,
        "is_supplement": is_supp,
        "priority": "MEDIUM",
        "signal_flags": [],
        "product_name": brand_name,
        "generic_name": generic_name,
        "applicant_sponsor": clean_text(item.get("sponsor_name") or (mfr_list[0] if mfr_list else "")) or "UNKNOWN SPONSOR",
        "contact_name": None,
        "country_code": None,
        "state": None,
        "city": None,
        "specialty_or_class": pharm_class,
        "product_code": None,
        "device_class": None,
        "decision_status": "Approved (AP)",
        "review_track": track,
        "date_received": None,
        "decision_date": decision_date,
        "review_days": None,
        "summary_text": f"{app_num} {sub_id} approved" + (f" ({cls_desc})" if cls_desc else ""),
        "official_url": official_url,
        "letter_pdf_url": letter_url,
    }
    rec["priority"], rec["signal_flags"] = classify_record(rec)
    rec["snapshot_sha256"] = compute_snapshot_sha256(rec)
    return rec


def get_openfda_json(url: str, timeout: float = 20.0, attempts: int = 3) -> dict:
    last_err: Exception | None = None
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(
            url,
            method="GET",
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return {"results": []}
            last_err = exc
            if exc.code in {429, 500, 502, 503, 504} and attempt < attempts:
                time.sleep(0.9 * attempt)
                continue
            raise
        except urllib.error.URLError as exc:
            last_err = exc
            if attempt < attempts:
                time.sleep(0.9 * attempt)
                continue
            raise
    raise RuntimeError(f"openFDA request failed: {last_err}")


def fetch_pathway(
    pathway: str,
    cutoff_str: str,
    keyword: str,
    applicant: str,
    originals_only: bool,
    limit: int,
    timeout: float,
) -> list[dict]:
    if pathway == "510K":
        endpoint, sort_field, base_search, normalizer = OPENFDA_510K_URL, "decision_date:desc", "", normalize_510k
    elif pathway == "PMA":
        endpoint, sort_field, base_search, normalizer = OPENFDA_PMA_URL, "decision_date:desc", "", normalize_pma
    else:
        endpoint, sort_field, base_search, normalizer = (
            OPENFDA_DRUGSFDA_URL,
            "submissions.submission_status_date:desc",
            "submissions.submission_status:AP",
            normalize_drugs_fda,
        )

    has_filters = bool(keyword or applicant or originals_only)
    page_size = 100 if has_filters else min(100, max(30, limit * 2))
    max_pages = 4 if has_filters else 2
    collected: list[dict] = []
    seen: set[str] = set()

    for page in range(max_pages):
        if len(collected) >= limit:
            break
        params = {"sort": sort_field, "limit": str(page_size), "skip": str(page * page_size)}
        if base_search:
            params["search"] = base_search
        data = get_openfda_json(f"{endpoint}?{urllib.parse.urlencode(params)}", timeout=timeout)
        rows = data.get("results") or []
        if not rows:
            break
        oldest: str | None = None
        for row in rows:
            rec = normalizer(row)
            if not rec or rec["record_id"] in seen:
                continue
            seen.add(rec["record_id"])
            if oldest is None or rec["decision_date"] < oldest:
                oldest = rec["decision_date"]
            if rec["decision_date"] < cutoff_str:
                continue
            if originals_only and rec["is_supplement"]:
                continue
            if applicant and applicant.lower() not in rec["applicant_sponsor"].lower():
                continue
            if keyword:
                hay = f"{rec['application_number']} {rec['product_name']} {rec.get('generic_name') or ''} {rec['applicant_sponsor']} {rec.get('specialty_or_class') or ''} {rec.get('summary_text') or ''}".lower()
                if keyword.lower() not in hay:
                    continue
            collected.append(rec)
            if len(collected) >= limit:
                break
        if oldest and oldest < cutoff_str:
            break
        if len(rows) < page_size:
            break

    return collected


def fetch_approvals(
    pathways: list[str] | None = None,
    days_back: int = 60,
    keyword: str = "",
    applicant: str = "",
    originals_only: bool = False,
    limit: int = 30,
    timeout: float = 20.0,
) -> tuple[list[dict], dict]:
    selected_pathways = pathways or ["510K", "PMA", "DRUGS_FDA"]
    days_back = max(1, min(365, int(days_back)))
    limit = max(1, min(200, int(limit)))
    today = datetime.datetime.now(datetime.timezone.utc).date()
    cutoff_str = (today - datetime.timedelta(days=days_back)).isoformat()

    buckets: list[list[dict]] = []
    for p in selected_pathways:
        buckets.append(fetch_pathway(p, cutoff_str, clean_text(keyword), clean_text(applicant), originals_only, limit, timeout))

    non_empty = [b for b in buckets if b]
    cursors = [0] * len(non_empty)
    merged: list[dict] = []
    seen: set[str] = set()
    while non_empty and len(merged) < limit:
        progressed = False
        for i, bucket in enumerate(non_empty):
            if len(merged) >= limit:
                break
            while cursors[i] < len(bucket):
                item = bucket[cursors[i]]
                cursors[i] += 1
                if item["record_id"] in seen:
                    continue
                seen.add(item["record_id"])
                merged.append(item)
                progressed = True
                break
        if not progressed:
            break

    merged.sort(key=lambda r: (r["decision_date"], PRIORITY_RANK.get(r["priority"], 0), r["record_id"]), reverse=True)
    rdays = [r["review_days"] for r in merged if isinstance(r.get("review_days"), int)]
    summary = {
        "returned_records": len(merged),
        "device_510k_count": sum(1 for r in merged if r["pathway"] == "510K"),
        "device_pma_count": sum(1 for r in merged if r["pathway"] == "PMA"),
        "drugs_fda_count": sum(1 for r in merged if r["pathway"] == "DRUGS_FDA"),
        "high_priority_count": sum(1 for r in merged if r["priority"] == "HIGH"),
        "avg_device_review_days": round(sum(rdays) / len(rdays)) if rdays else None,
        "pathways_requested": selected_pathways,
        "days_back": days_back,
        "queried_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return merged, summary


def escape_md(val: object) -> str:
    return clean_text(val).replace("|", "\\|")


def render_markdown(records: list[dict], summary: dict) -> str:
    lines = [
        "# US FDA 510(k), PMA & Drugs@FDA Approvals Brief",
        "",
        f"- Generated (UTC): `{summary['queried_at_utc']}`",
        f"- Lookback: `{summary['days_back']}` days | Pathways: `{', '.join(summary['pathways_requested'])}`",
        f"- Returned decisions: **{summary['returned_records']}** (`{summary['device_510k_count']}` 510(k), `{summary['device_pma_count']}` PMA, `{summary['drugs_fda_count']}` Drugs@FDA, `{summary['high_priority_count']}` HIGH priority)",
        "",
    ]

    if records:
        lines.extend(
            [
                "| Decision Date | Pathway | Priority | App # | Product / Device | Applicant / Sponsor | Specialty / Class | Review Days | FDA |",
                "| --- | --- | --- | --- | --- | --- | --- | ---: | --- |",
            ]
        )
        for r in records:
            rd = f"{r['review_days']}d" if r["review_days"] is not None else "--"
            lines.append(
                f"| {r['decision_date']} | `{r['pathway']}` | **{r['priority']}** | `{r['application_number']}` | "
                f"{escape_md(r['product_name'])} | {escape_md(r['applicant_sponsor'])} | "
                f"{escape_md(r['specialty_or_class'] or '--')} | {rd} | [View]({r['official_url']}) |"
            )
        lines.append("")
    else:
        lines.extend(["No matching FDA approvals or clearances found for the selected filters.", ""])

    lines.extend(
        [
            "---",
            f"Run automated daily FDA 510(k), PMA & drug approval feeds (128 MB, n8n/MCP ready) via the hosted Apify Actor: {APIFY_ACTOR_URL}",
            f"Need custom MedTech/Pharma competitor approval watchlists? Visit {PASTLIGHT_URL}",
        ]
    )
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fetch_fda_approvals.py",
        description="Fetch live US FDA 510(k) device clearances, Class III PMA approvals, and Drugs@FDA approvals via openFDA.",
    )
    parser.add_argument("--pathways", default="510K,PMA,DRUGS_FDA", help="Comma-separated pathways: 510K,PMA,DRUGS_FDA.")
    parser.add_argument("--days", type=int, default=60, help="Decision lookback window in calendar days (1-365).")
    parser.add_argument("--query", default="", help="Optional keyword filter across product, sponsor, specialty, and summary.")
    parser.add_argument("--applicant", default="", help="Optional applicant/sponsor substring filter.")
    parser.add_argument("--originals-only", action="store_true", help="Exclude PMA and Drugs@FDA supplements.")
    parser.add_argument("--limit", type=int, default=30, help="Maximum deduplicated records (1-200).")
    parser.add_argument("--json", action="store_true", help="Emit JSON output instead of Markdown.")
    parser.add_argument("--out", default="", help="Optional output file path.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    raw_p = [re.sub(r"[^A-Z0-9_]", "", clean_text(x).upper()) for x in args.pathways.split(",") if clean_text(x)]
    pathways = [p for p in raw_p if p in {"510K", "PMA", "DRUGS_FDA"}] or ["510K", "PMA", "DRUGS_FDA"]

    records, summary = fetch_approvals(
        pathways=pathways,
        days_back=args.days,
        keyword=args.query,
        applicant=args.applicant,
        originals_only=bool(args.originals_only),
        limit=args.limit,
    )

    if args.json:
        output = json.dumps({"summary": summary, "records": records}, indent=2, ensure_ascii=False) + "\n"
    else:
        output = render_markdown(records, summary)

    if args.out:
        pathlib.Path(args.out).write_text(output, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
