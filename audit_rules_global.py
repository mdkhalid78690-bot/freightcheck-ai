from datetime import datetime
from typing import Dict, Any, List


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        if isinstance(val, str):
            val = val.replace("$", "").replace("£", "").replace(",", "").strip()
        return float(val)
    except (ValueError, TypeError):
        return default


def _parse_iso_dt(dt_str: Any):
    if not dt_str or not isinstance(dt_str, str):
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(dt_str.strip(), fmt)
        except ValueError:
            continue
    return None


def run_global_3way_audit(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic US/UK 3-Way Freight Audit Engine.
    Reconciles Rate Confirmation vs. BOL/POD vs. Carrier Invoice in USD or GBP.
    """
    currency = str(data.get("currency", "USD")).upper().strip()
    sym = "£" if currency == "GBP" else "$"

    keys = data.get("shipment_join_keys", {}) or {}
    rate_con = data.get("rate_confirmation", {}) or {}
    bol = data.get("bol_and_pod", {}) or {}
    inv = data.get("carrier_invoice", {}) or {}

    findings: List[Dict[str, Any]] = []
    total_overcharge = 0.0

    # Extract line items by standardized code
    line_items = inv.get("line_items", []) or []
    billed_by_code: Dict[str, float] = {}
    sum_line_items = 0.0
    for item in line_items:
        code = str(item.get("code", "OTHER")).upper().strip()
        amt = _to_float(item.get("amount", 0.0))
        billed_by_code[code] = billed_by_code.get(code, 0.0) + amt
        sum_line_items += amt

    invoice_total = _to_float(inv.get("invoice_total", sum_line_items))

    # RULE G-01: Invoice Arithmetic Integrity
    if line_items and abs(sum_line_items - invoice_total) > 1.00:
        diff = round(invoice_total - sum_line_items, 2)
        if diff > 0:
            total_overcharge += diff
        findings.append({
            "rule": "G-01 | Invoice Arithmetic Check",
            "status": "WARNING",
            "overcharge": max(0.0, diff),
            "detail": f"Line items sum to {sym}{sum_line_items:,.2f}, but stated invoice total is {sym}{invoice_total:,.2f} (variance: {sym}{diff:,.2f})."
        })
    else:
        findings.append({
            "rule": "G-01 | Invoice Arithmetic Check",
            "status": "CLEAN",
            "overcharge": 0.0,
            "detail": f"Line-item arithmetic verified ({sym}{invoice_total:,.2f})."
        })

    # RULE G-02: Base Linehaul Rate Match (Rate Con vs. Invoice)
    agreed_linehaul = _to_float(rate_con.get("base_linehaul", 0.0))
    billed_linehaul = billed_by_code.get("LINEHAUL", 0.0)
    if agreed_linehaul > 0 and billed_linehaul > 0:
        lh_diff = round(billed_linehaul - agreed_linehaul, 2)
        if lh_diff > 1.00:
            total_overcharge += lh_diff
            findings.append({
                "rule": "G-02 | Base Linehaul Rate Variance",
                "status": "WARNING",
                "overcharge": lh_diff,
                "detail": f"Carrier billed {sym}{billed_linehaul:,.2f} vs. Rate Confirmation agreed {sym}{agreed_linehaul:,.2f} (overcharge: {sym}{lh_diff:,.2f})."
            })
        else:
            findings.append({
                "rule": "G-02 | Base Linehaul Rate Variance",
                "status": "CLEAN",
                "overcharge": 0.0,
                "detail": f"Base linehaul matches Rate Confirmation ({sym}{agreed_linehaul:,.2f})."
            })

    # RULE G-03: Fuel Surcharge (FSC) Validation
    fsc_type = str(rate_con.get("fuel_surcharge_type", "UNKNOWN")).upper().strip()
    agreed_fsc = _to_float(rate_con.get("fuel_surcharge_amount", 0.0))
    billed_fsc = billed_by_code.get("FSC", 0.0)
    if fsc_type == "INCLUDED" and billed_fsc > 0:
        total_overcharge += billed_fsc
        findings.append({
            "rule": "G-03 | Fuel Surcharge (FSC) Audit",
            "status": "WARNING",
            "overcharge": billed_fsc,
            "detail": f"Rate Confirmation specifies all-in rate (Fuel INCLUDED), but carrier billed separate FSC of {sym}{billed_fsc:,.2f}."
        })
    elif agreed_fsc > 0 and (billed_fsc - agreed_fsc) > 1.00:
        fsc_diff = round(billed_fsc - agreed_fsc, 2)
        total_overcharge += fsc_diff
        findings.append({
            "rule": "G-03 | Fuel Surcharge (FSC) Audit",
            "status": "WARNING",
            "overcharge": fsc_diff,
            "detail": f"Billed FSC {sym}{billed_fsc:,.2f} exceeds contracted FSC {sym}{agreed_fsc:,.2f} by {sym}{fsc_diff:,.2f}."
        })
    else:
        findings.append({
            "rule": "G-03 | Fuel Surcharge (FSC) Audit",
            "status": "CLEAN",
            "overcharge": 0.0,
            "detail": f"Fuel surcharge compliant ({sym}{billed_fsc:,.2f})."
        })

    # RULE G-04: Detention Timestamp & Free-Time Audit
    billed_detention = billed_by_code.get("DETENTION", 0.0)
    if billed_detention > 0:
        free_hrs = _to_float(rate_con.get("free_detention_hours", 2.0), 2.0)
        det_rate = _to_float(rate_con.get("detention_rate_per_hour", 75.0), 75.0)
        in_dt = _parse_iso_dt(bol.get("delivery_in_time"))
        out_dt = _parse_iso_dt(bol.get("delivery_out_time"))

        if not in_dt or not out_dt or out_dt <= in_dt:
            total_overcharge += billed_detention
            findings.append({
                "rule": "G-04 | Detention Timestamp Audit",
                "status": "WARNING",
                "overcharge": billed_detention,
                "detail": f"Carrier billed {sym}{billed_detention:,.2f} detention without valid signed IN/OUT dock timestamps on POD."
            })
        else:
            total_dock_hrs = (out_dt - in_dt).total_seconds() / 3600.0
            billable_hrs = max(0.0, round(total_dock_hrs - free_hrs, 2))
            expected_det = round(billable_hrs * det_rate, 2)
            det_diff = round(billed_detention - expected_det, 2)
            if det_diff > 1.00:
                total_overcharge += det_diff
                findings.append({
                    "rule": "G-04 | Detention Timestamp Audit",
                    "status": "WARNING",
                    "overcharge": det_diff,
                    "detail": (
                        f"Dock time {total_dock_hrs:.2f} hrs minus {free_hrs:.1f} hrs free time = {billable_hrs:.2f} billable hrs "
                        f"({sym}{expected_det:,.2f} max at {sym}{det_rate:,.2f}/hr). Carrier billed {sym}{billed_detention:,.2f} "
                        f"(overcharge: {sym}{det_diff:,.2f})."
                    )
                })
            else:
                findings.append({
                    "rule": "G-04 | Detention Timestamp Audit",
                    "status": "CLEAN",
                    "overcharge": 0.0,
                    "detail": f"Detention verified against POD timestamps ({billable_hrs:.2f} billable hrs = {sym}{billed_detention:,.2f})."
                })

    # RULE G-05: Lumper Receipt vs. Billed Markup
    billed_lumper = billed_by_code.get("LUMPER", 0.0)
    if billed_lumper > 0:
        receipt_ok = bool(bol.get("lumper_receipt_attached", False))
        receipt_amt = _to_float(bol.get("lumper_receipt_amount", 0.0))
        if not receipt_ok or receipt_amt <= 0:
            total_overcharge += billed_lumper
            findings.append({
                "rule": "G-05 | Lumper Receipt Verification",
                "status": "WARNING",
                "overcharge": billed_lumper,
                "detail": f"Carrier billed {sym}{billed_lumper:,.2f} lumper fee with no supporting warehouse lumper receipt attached."
            })
        elif (billed_lumper - receipt_amt) > 0.50:
            lumper_diff = round(billed_lumper - receipt_amt, 2)
            total_overcharge += lumper_diff
            findings.append({
                "rule": "G-05 | Lumper Receipt Verification",
                "status": "WARNING",
                "overcharge": lumper_diff,
                "detail": f"Unapproved lumper markup: receipt shows {sym}{receipt_amt:,.2f}, carrier billed {sym}{billed_lumper:,.2f} (excess: {sym}{lumper_diff:,.2f})."
            })
        else:
            findings.append({
                "rule": "G-05 | Lumper Receipt Verification",
                "status": "CLEAN",
                "overcharge": 0.0,
                "detail": f"Lumper fee matches attached warehouse receipt ({sym}{receipt_amt:,.2f})."
            })

    # RULE G-06: LTL Re-Weigh & Re-Class Check
    dec_wt = _to_float(bol.get("declared_weight_lbs", 0.0))
    bill_wt = _to_float(inv.get("billed_weight_lbs", 0.0))
    dec_cls = str(bol.get("declared_freight_class", "")).strip()
    bill_cls = str(inv.get("billed_freight_class", "")).strip()
    wi_cert = bool(bol.get("wi_certificate_attached", False))

    if ((dec_wt > 0 and bill_wt > dec_wt * 1.02) or (dec_cls and bill_cls and dec_cls != bill_cls)) and not wi_cert:
        findings.append({
            "rule": "G-06 | LTL Weight & Class Re-Rating Check",
            "status": "WARNING",
            "overcharge": 0.0,
            "detail": f"Billed weight/class ({bill_wt:,.0f} lbs / Class {bill_cls}) differs from BOL ({dec_wt:,.0f} lbs / Class {dec_cls}) without a certified W&I inspection certificate."
        })

    # RULE G-07: POD Signature & OS&D Gate
    sig_present = bool(bol.get("receiver_signature_present", True))
    osd = str(bol.get("osd_notations", "NONE")).upper().strip()
    if not sig_present or osd not in ("NONE", "", "CLEAN"):
        findings.append({
            "rule": "G-07 | Proof of Delivery (POD) & OS&D Gate",
            "status": "WARNING",
            "overcharge": 0.0,
            "detail": f"POD Signature Present: {sig_present} | OS&D Exception Notation: {osd}. Hold payout until delivery exception is cleared."
        })
    else:
        findings.append({
            "rule": "G-07 | Proof of Delivery (POD) & OS&D Gate",
            "status": "CLEAN",
            "overcharge": 0.0,
            "detail": "Signed clean Proof of Delivery (POD) verified with zero OS&D exceptions."
        })

    total_overcharge = round(total_overcharge, 2)
    approved_payable = round(max(0.0, invoice_total - total_overcharge), 2)
    has_warnings = any(f["status"] == "WARNING" for f in findings)
    verdict = "HOLD FOR SHORT-PAY / REVIEW" if (total_overcharge > 0 or has_warnings) else "APPROVED FOR PAYOUT"

    # Format Markdown Report compatible with FreightCheck PDF generator
    lines = [
        "### 1. Global Shipment Classification & 3-Way Match Keys",
        f"- **Market & Currency:** {currency} ({sym})",
        f"- **Carrier / SCAC / MC:** {keys.get('carrier_name', 'N/A')} (SCAC: {keys.get('carrier_scac', 'N/A')} | {keys.get('carrier_mc_number', 'N/A')})",
        f"- **Join Keys:** Load #: {keys.get('load_number', 'N/A')} | BOL #: {keys.get('bol_number', 'N/A')} | PRO #: {keys.get('pro_number', 'N/A')}",
        f"- **Invoice Number & Date:** {inv.get('invoice_number', 'N/A')} | {inv.get('invoice_date', 'N/A')}",
        f"- **Route & Mode:** {rate_con.get('origin', 'N/A')} -> {rate_con.get('destination', 'N/A')} ({rate_con.get('mode', 'FTL')})",
        f"- **Financial Summary:** Billed: {sym}{invoice_total:,.2f} | Approved Payable: {sym}{approved_payable:,.2f} | Recoverable Overcharge: {sym}{total_overcharge:,.2f}",
        "",
        "---",
        "",
        "### 2. Deterministic 3-Way Audit Findings",
    ]
    for f in findings:
        lines.append(f"- **{f['rule']}:** [{f['status']}]")
        lines.append(f"  * {f['detail']}")

    lines.extend([
        "",
        "---",
        "",
        "### 3. Executive Decision & Carrier Short-Pay Notice",
        f"**Verdict: {verdict}**",
        "",
        "Recommended Action:",
        f"1. **Approved Payout Amount:** {sym}{approved_payable:,.2f} (Short-Pay Deduction: {sym}{total_overcharge:,.2f}).",
        "2. **Issue Short-Pay Remittance Notice:** Send flagged rule codes above to carrier billing/factoring desk prior to ACH/BACS release.",
        "3. **Require Supporting Proof:** Do not release withheld detention or lumper adjustments without timestamped POD and original lumper receipts."
    ])

    return {
        "currency": currency,
        "symbol": sym,
        "invoice_total": invoice_total,
        "approved_payable": approved_payable,
        "total_overcharge": total_overcharge,
        "verdict": verdict,
        "findings": findings,
        "markdown_report": "\n".join(lines),
    }


SAMPLE_US_COLDCHAIN_PACKET = {
    "currency": "USD",
    "shipment_join_keys": {
        "carrier_name": "Midwest ColdExpress Freight LLC",
        "carrier_scac": "MWCE",
        "carrier_mc_number": "MC-948210",
        "load_number": "LD-904821",
        "bol_number": "BOL-7741209",
        "pro_number": "PRO-55109283"
    },
    "rate_confirmation": {
        "mode": "REEFER (34F)",
        "origin": "Chicago, IL (60601)",
        "destination": "Dallas, TX (75201)",
        "base_linehaul": 2450.00,
        "fuel_surcharge_type": "INCLUDED",
        "fuel_surcharge_amount": 0.00,
        "free_detention_hours": 2.0,
        "detention_rate_per_hour": 75.00
    },
    "bol_and_pod": {
        "declared_weight_lbs": 41500,
        "declared_freight_class": "70",
        "delivery_in_time": "2026-11-19T14:00:00",
        "delivery_out_time": "2026-11-19T17:30:00",
        "receiver_signature_present": True,
        "osd_notations": "NONE",
        "lumper_receipt_attached": True,
        "lumper_receipt_amount": 215.00,
        "wi_certificate_attached": True
    },
    "carrier_invoice": {
        "invoice_number": "INV-883920",
        "invoice_date": "2026-11-21",
        "billed_weight_lbs": 41500,
        "billed_freight_class": "70",
        "line_items": [
            {"code": "LINEHAUL", "description": "Base Reefer Linehaul", "amount": 2450.00},
            {"code": "FSC", "description": "Fuel Surcharge", "amount": 310.00},
            {"code": "DETENTION", "description": "Delivery Detention (4.0 hrs)", "amount": 300.00},
            {"code": "LUMPER", "description": "Cold Storage Unloading Fee", "amount": 265.00}
        ],
        "invoice_total": 3325.00
    }
}
