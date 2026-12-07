import streamlit as st
from groq import Groq
import pypdf
import io
import json
import re
from fpdf import FPDF
from audit_rules_global import run_global_3way_audit, SAMPLE_US_COLDCHAIN_PACKET

# 1. Page Configuration & Professional Styling
st.set_page_config(
    page_title="FreightCheck AI | Global Logistics Document Auditor",
    page_icon="📦",
    layout="wide"
)

st.markdown("""
    <style>
    .metric-card {
        background-color: #f8f9fa;
        border-radius: 8px;
        padding: 12px;
        border-left: 4px solid #0066cc;
    }
    </style>
""", unsafe_allow_html=True)

st.title("📦 FreightCheck AI")
st.caption("Enterprise Logistics Document Auditor & 3-Way Discrepancy Engine (India Domestic & Global US/UK)")

# 2. PDF Generator Helper (Supports INR, USD $, and GBP £)
def create_pdf_report(report_text: str, title: str = "FreightCheck AI - Forensic Audit Report") -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title Header
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(w=pdf.epw, h=9, text=title, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Map symbols safely for Latin-1 PDF output ($ and £ are natively supported in Latin-1)
    text_clean = (
        report_text.replace("₹", "INR ")
        .replace("➔", "->")
        .replace("•", "-")
        .replace("✅", "[OK]")
        .replace("📦", "")
        .replace("⚡", "")
        .replace("🔍", "")
        .replace("📄", "")
        .replace("📥", "")
    )
    clean_encoded = text_clean.encode("latin-1", "replace").decode("latin-1")

    for line in clean_encoded.split("\n"):
        line_str = line.strip()
        if not line_str or set(line_str).issubset({"-", "|", " "}):
            if not line_str:
                pdf.ln(2)
            continue

        pdf.set_x(pdf.l_margin)

        if line_str.startswith("###"):
            header_text = line_str.lstrip("#").strip()
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(w=pdf.epw, h=6, text=header_text, new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=9)
        elif line_str.startswith("**Verdict:") or line_str.startswith("Verdict:"):
            pdf.set_font("Helvetica", "B", 10)
            pdf.multi_cell(w=pdf.epw, h=5, text=line_str.replace("**", ""), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=9)
        else:
            pdf.multi_cell(w=pdf.epw, h=4.5, text=line_str.replace("**", ""), new_x="LMARGIN", new_y="NEXT")

    return bytes(pdf.output())


def extract_text_from_file(uploaded_file) -> str:
    uploaded_file.seek(0)
    text = ""
    if uploaded_file.name.lower().endswith(".pdf"):
        pdf_reader = pypdf.PdfReader(io.BytesIO(uploaded_file.read()))
        for page in pdf_reader.pages:
            text += (page.extract_text() or "") + "\n"
    else:
        text = uploaded_file.read().decode("utf-8", errors="ignore")
    return text.strip()


def parse_llm_json(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


# 3. Secure API Key Retrieval
try:
    GROQ_API_KEY = st.secrets["GROQ_API_KEY"].strip()
except Exception:
    GROQ_API_KEY = None

# 4. Domestic Sample Reports
SAMPLE_AUDIT_TEXT = """### 1. Document Classification & Key Extraction

- Document Type: Lorry Receipt / Consignment Note (Bilty)
- Document Number & Date: DEC-BLR-2026-88412 | 27-10-2026
- Carrier / Transporter Name: Deccan Express Logistics Pvt Ltd
- Consignor (Sender): Apex Industrial Tools Pvt Ltd (GSTIN: 29AABCA1234F1Z5) | Invoice: INV-45920 (Value: INR 8,45,000)
- Consignee (Receiver): Metro Hyper Retail Logistics Hub (GSTIN: 29XYZPA9876Q1Z2) | E-Way Bill: 531098234710 (Expiry: 28-10-2026)
- Origin & Destination: Peenya Industrial Area, Bengaluru, Karnataka -> Whitefield Warehouse Cluster, Bengaluru, Karnataka
- Vehicle / Container / Seal Number: Vehicle: KA-01-AG-4912 | Seal Number: SL-99214-B (Intact) | Driver: Ramesh Kumar (+91 98450 12345)
- Weight & Volume (Gross / Net / Chargeable):
  * Declared Gross Cargo Weight (Invoice): 4,850 KG
  * Weighbridge Gross Weight (Laden Truck): 5,200 KG
  * Tare Weight (Truck): 3,200 KG
  * Actual Net Cargo Weight: 2,000 KG
  * Quantity / Package: 40 Wooden Crates
- Total Freight Charges & Currency:
  * Total: INR 20,500
  * Base Freight: INR 18,500
  * Loading / Hamali: INR 1,200
  * Toll / Surcharge: INR 800
  * Terms: To Be Billed / Consignee Account

---

### 2. Discrepancy & Red Flag Audit

- Mandatory Fields Check: [CLEAN]
  * Consignor and Consignee GSTINs, addresses, invoice number, and e-way bill number present.

- Calculations & Charge Verification: [WARNING]
  * Freight Charges: Line items tally correctly (18,500 + 1,200 + 800 = INR 20,500). Goods Transport Agency (GTA) GST status omitted.
  * Severe Weight Calculation Error: Weighbridge net is 2,000 KG vs Declared 4,850 KG (shortfall of 2,850 KG / 58% missing weight).
  * Discrepancy note errantly conflates total vehicle weight with cargo payload.

- Risk & Liability Warnings: [WARNING]
  * En-Route Regulatory Risk: Variance between E-Way bill declared weight and physical net weight violates Section 129 of CGST Act.
  * Cargo Shortage Hazard: Potential missing crates or faulty weighbridge tare record.

---

### 3. Executive Decision & Recommended Action

Verdict: HOLD FOR REVIEW

Recommended Action:
1. Immediate Vehicle Hold: Halt unloading immediately.
2. Gross Re-Weighing: Require KA-01-AG-4912 to undergo secondary weighbridge verification.
3. Crate Audit: Inspect seal SL-99214-B and conduct physical crate count across 40 crates.
4. Correct Bilty & E-Way Bill: Amend LR with verified net weight prior to handover."""

SAMPLE_3_AUDIT_TEXT = """### 1. Document Classification & Key Extraction

- Document Type: Tax Invoice & Consignment Note (Bilty)
- Document Number & Date: Invoice/LR No: SRL-MUM-2026-90412 | Date: 26-10-2026
- Carrier / Transporter Name: Surya Roadways & Logistics Services
- Consignor (Sender): Godrej Industrial Chemicals Ltd (Maharashtra - GSTIN 27AAACG1122K1Z8)
- Consignee (Receiver): Southern Agro Fertilizers Pvt Ltd (Tamil Nadu - GSTIN 33AABCS4455L1Z1)
- Vehicle & Seal: MH-43-BP-7819 | Seal: SR-SEAL-88219
- Weight Particulars: Declared: 7,500 kg (150 Bags) | Weighbridge Net: 6,800 kg
- Billed Total: INR 54,285.00 (Base: 42,000 + Fuel: 4,200 + Loading: 2,000 + Detention: 1,500)

---

### 2. Discrepancy & Red Flag Audit

- Weight Reconciliation: Declared 7,500 kg vs. Weighbridge 6,800 kg (700 kg / 14 bags missing). [WARNING]
- E-Way Bill Validity: Expired on 23-10-2026; dispatch date is 26-10-2026. High risk of Sec 129 seizure. [WARNING]
- Arithmetic Integrity: Line items total INR 49,700, but stated subtotal is INR 51,700 (INR 2,000 unexplained overcharge). [WARNING]
- GST Classification: Interstate trip (MH -> TN) charged as CGST/SGST instead of IGST 5%. [WARNING]
- Consignee Receipt: Consignee signature field is unsigned upon delivery. [WARNING]

---

### 3. Executive Decision & Action

Verdict: HOLD FOR REVIEW
- Reconcile physical shortage of 14 bags at dispatch hub.
- Issue corrected invoice removing INR 2,000 math gap and charging 5% IGST.
- Re-generate valid E-Way Bill before road transit clearance."""

# 5. Market Mode Selector
market_mode = st.radio(
    "Select Audit Region & Ruleset:",
    ["🌎 Global US / UK (USD $ / GBP £ — 3-Way Match)", "🇮🇳 India Domestic (INR — LR / E-Way / GST)"],
    horizontal=True
)
st.markdown("---")

# ==============================================================================
# MODE A: GLOBAL US / UK 3-WAY AUDIT ENGINE
# ==============================================================================
if market_mode.startswith("🌎"):
    col_upload, col_result = st.columns([1, 1], gap="medium")

    with col_upload:
        st.subheader("1. Upload Shipment Packet (US / UK)")
        currency_opt = st.selectbox("Default Currency", ["USD ($)", "GBP (£)"])
        default_curr = "GBP" if "GBP" in currency_opt else "USD"

        uploaded_files = st.file_uploader(
            "Upload Rate Confirmation, BOL / Signed POD, and Carrier Invoice (1 or multiple files)",
            type=["pdf", "txt"],
            accept_multiple_files=True,
            key="global_uploader"
        )

        st.markdown("---")
        st.markdown("**Quick Client Demo (US Cold-Chain 3-Way Match)**")
        demo_us_btn = st.button("⚡ Load Sample US Cold-Chain Packet (USD)", use_container_width=True)

        if uploaded_files:
            st.info(f"📄 {len(uploaded_files)} file(s) ready: " + ", ".join([f.name for f in uploaded_files]))

    with col_result:
        st.subheader("2. 3-Way Forensic Audit & Short-Pay Report")

        if demo_us_btn:
            audit_res = run_global_3way_audit(SAMPLE_US_COLDCHAIN_PACKET)
            sym = audit_res["symbol"]
            m1, m2, m3 = st.columns(3)
            m1.metric("Billed Total", f"{sym}{audit_res['invoice_total']:,.2f}")
            m2.metric("Approved Payout", f"{sym}{audit_res['approved_payable']:,.2f}")
            m3.metric("Overcharge Caught", f"{sym}{audit_res['total_overcharge']:,.2f}")

            st.markdown(audit_res["markdown_report"])
            pdf_bytes = create_pdf_report(
                audit_res["markdown_report"],
                title="FreightCheck AI - Global 3-Way Freight Audit Report"
            )
            st.download_button(
                label="📥 Download Short-Pay Audit Report (.pdf)",
                data=pdf_bytes,
                file_name="FreightCheck_US_Sample_Audit.pdf",
                mime="application/pdf",
                use_container_width=True
            )

        elif uploaded_files:
            run_global_btn = st.button("🔍 Run Global 3-Way Audit", type="primary", use_container_width=True)

            if run_global_btn:
                if not GROQ_API_KEY:
                    st.error("Setup Incomplete: Please add `GROQ_API_KEY` to your Streamlit Cloud Secrets dashboard.")
                    st.stop()

                combined_docs = []
                for f in uploaded_files:
                    try:
                        txt = extract_text_from_file(f)
                        if txt:
                            combined_docs.append(f"=== DOCUMENT: {f.name} ===\n{txt}")
                    except Exception as e:
                        st.error(f"Error reading {f.name}: {e}")
                        st.stop()

                full_doc_text = "\n\n".join(combined_docs)
                if not full_doc_text.strip():
                    st.error("No readable text found in the uploaded files.")
                    st.stop()

                extraction_prompt = f"""You are a precision freight document parser for US and UK logistics.
Extract structured data from the freight documents below (which may include a Rate Confirmation, Bill of Lading / POD, Lumper Receipt, and Carrier Invoice).
Return ONLY valid JSON matching this exact schema (use null or 0 if a field is missing; do not include markdown commentary):

{{
  "currency": "USD or GBP (default to {default_curr} if unclear)",
  "shipment_join_keys": {{
    "carrier_name": "string",
    "carrier_scac": "string",
    "carrier_mc_number": "string",
    "load_number": "string",
    "bol_number": "string",
    "pro_number": "string"
  }},
  "rate_confirmation": {{
    "mode": "FTL | LTL | REEFER",
    "origin": "City, State/Postcode",
    "destination": "City, State/Postcode",
    "base_linehaul": 0.0,
    "fuel_surcharge_type": "INCLUDED | SEPARATE | UNKNOWN",
    "fuel_surcharge_amount": 0.0,
    "free_detention_hours": 2.0,
    "detention_rate_per_hour": 75.0
  }},
  "bol_and_pod": {{
    "declared_weight_lbs": 0.0,
    "declared_freight_class": "string",
    "delivery_in_time": "YYYY-MM-DDTHH:MM:SS or null",
    "delivery_out_time": "YYYY-MM-DDTHH:MM:SS or null",
    "receiver_signature_present": true,
    "osd_notations": "NONE or exact shortage/damage text",
    "lumper_receipt_attached": false,
    "lumper_receipt_amount": 0.0,
    "wi_certificate_attached": false
  }},
  "carrier_invoice": {{
    "invoice_number": "string",
    "invoice_date": "string",
    "billed_weight_lbs": 0.0,
    "billed_freight_class": "string",
    "line_items": [
      {{"code": "LINEHAUL | FSC | DETENTION | LUMPER | OTHER", "description": "string", "amount": 0.0}}
    ],
    "invoice_total": 0.0
  }}
}}

DOCUMENTS:
\"\"\"
{full_doc_text}
\"\"\"
"""
                with st.spinner("Extracting 3-Way Match fields & running deterministic audit rules..."):
                    try:
                        groq_client = Groq(api_key=GROQ_API_KEY)
                        completion = groq_client.chat.completions.create(
                            model="openai/gpt-oss-120b",
                            messages=[{"role": "user", "content": extraction_prompt}],
                            temperature=0.0,
                        )
                        raw_json = completion.choices[0].message.content or "{}"
                        structured_data = parse_llm_json(raw_json)
                        if not structured_data.get("currency"):
                            structured_data["currency"] = default_curr

                        audit_res = run_global_3way_audit(structured_data)
                        sym = audit_res["symbol"]

                        m1, m2, m3 = st.columns(3)
                        m1.metric("Billed Total", f"{sym}{audit_res['invoice_total']:,.2f}")
                        m2.metric("Approved Payout", f"{sym}{audit_res['approved_payable']:,.2f}")
                        m3.metric("Overcharge Caught", f"{sym}{audit_res['total_overcharge']:,.2f}")

                        st.markdown(audit_res["markdown_report"])
                        pdf_output = create_pdf_report(
                            audit_res["markdown_report"],
                            title="FreightCheck AI - Global 3-Way Freight Audit Report"
                        )
                        st.download_button(
                            label="📥 Download Short-Pay Audit Report (.pdf)",
                            data=pdf_output,
                            file_name=f"FreightCheck_Global_Audit_{uploaded_files[0].name}.pdf",
                            mime="application/pdf",
                            use_container_width=True
                        )
                    except Exception as err:
                        st.error(f"Global Audit Error: {err}")
        else:
            st.info("Upload a Rate Confirmation, BOL/POD, and Carrier Invoice on the left—or click the US Cold-Chain sample button to test the 3-way engine.")

# ==============================================================================
# MODE B: INDIA DOMESTIC ENGINE (ORIGINAL WORKFLOW PRESERVED)
# ==============================================================================
else:
    col_upload, col_result = st.columns([1, 1], gap="medium")

    with col_upload:
        st.subheader("1. Upload Document")
        uploaded_file = st.file_uploader(
            "Upload Lorry Receipt (LR), Bill of Lading (BL), or Freight Invoice",
            type=["pdf", "txt"],
            key="india_uploader"
        )

        st.markdown("---")
        st.markdown("**Quick Client Demo**")
        col_btn1, col_btn2 = st.columns(2)
        with col_btn1:
            demo_btn_1 = st.button("⚡ Load Sample 1 (LR)", use_container_width=True)
        with col_btn2:
            demo_btn_2 = st.button("⚡ Load Sample 2 (Invoice)", use_container_width=True)

        if uploaded_file is not None:
            st.info(f"📄 File loaded: **{uploaded_file.name}** ({uploaded_file.size / 1024:.1f} KB)")

    with col_result:
        st.subheader("2. Audit & Compliance Analysis")

        if demo_btn_1:
            st.success("✅ Sample 1 Loaded: Deccan Express Consignment Note")
            st.markdown(SAMPLE_AUDIT_TEXT)
            pdf_bytes = create_pdf_report(SAMPLE_AUDIT_TEXT)
            st.download_button(
                label="📥 Download Audit Summary (.pdf)",
                data=pdf_bytes,
                file_name="FreightCheck_Audit_Sample_LR.pdf",
                mime="application/pdf",
                use_container_width=True
            )
        elif demo_btn_2:
            st.success("✅ Sample 2 Loaded: Surya Roadways Freight Invoice")
            st.markdown(SAMPLE_3_AUDIT_TEXT)
            pdf_bytes = create_pdf_report(SAMPLE_3_AUDIT_TEXT)
            st.download_button(
                label="📥 Download Audit Summary (.pdf)",
                data=pdf_bytes,
                file_name="FreightCheck_Audit_Sample_Invoice.pdf",
                mime="application/pdf",
                use_container_width=True
            )
        elif uploaded_file is not None:
            audit_button = st.button("🔍 Run Full Logistics Audit", type="primary", use_container_width=True)

            if audit_button:
                if not GROQ_API_KEY:
                    st.error("Setup Incomplete: Please add `GROQ_API_KEY` to your Streamlit Cloud Secrets dashboard.")
                    st.stop()

                try:
                    extracted_text = extract_text_from_file(uploaded_file)
                except Exception as e:
                    st.error(f"Error reading document: {e}")
                    st.stop()

                if not extracted_text:
                    st.error("The uploaded document contains no readable text. Please try another file.")
                    st.stop()

                ai_prompt = f"""You are an expert freight and logistics compliance auditor. Conduct a rigorous, forensic audit of the attached freight document text.

DOCUMENT CONTENT:
\"\"\"
{extracted_text}
\"\"\"

Structure your response strictly using these Markdown sections:

### 1. Document Classification & Key Extraction
- **Document Type:** (e.g., Lorry Receipt / Bilty, Bill of Lading, Freight Tax Invoice, Delivery Challan)
- **Document Number & Date:** 
- **Carrier / Transporter Name:** 
- **Consignor (Sender):** 
- **Consignee (Receiver):** 
- **Origin & Destination:** 
- **Vehicle / Container / Seal Number:** 
- **Weight & Volume (Gross / Net / Chargeable):** 
- **Total Freight Charges & Currency:**

### 2. Discrepancy & Red Flag Audit
Scan every field and mark status clearly with [CLEAN] or [WARNING]:
- **Mandatory Fields Check:** (Are dates, authorized signatures, company stamps, and consignment numbers present?)
- **Calculations & Charge Verification:** (Do the weight, unit rate, and total line items tally without arithmetic error?)
- **Risk & Liability Warnings:** (Check for missing driver signatures, absent seal numbers, damaged goods remarks, or vague delivery terms)

### 3. Executive Decision & Recommended Action
Provide a clear verdict: **APPROVED**, **HOLD FOR REVIEW**, or **REJECTED**, followed by the exact operational next step for the dispatch/billing manager.
"""

                audit_container = st.empty()
                full_report = ""

                with st.spinner("Connecting to Groq High-Speed Engine..."):
                    try:
                        groq_client = Groq(api_key=GROQ_API_KEY)
                        stream = groq_client.chat.completions.create(
                            model="openai/gpt-oss-120b",
                            messages=[{"role": "user", "content": ai_prompt}],
                            temperature=0.1,
                            stream=True,
                        )

                        for chunk in stream:
                            content = chunk.choices[0].delta.content or ""
                            full_report += content
                            audit_container.markdown(full_report)

                        st.success("Audit Completed Successfully")
                        pdf_output = create_pdf_report(full_report)
                        st.download_button(
                            label="📥 Download Audit Summary (.pdf)",
                            data=pdf_output,
                            file_name=f"FreightCheck_Audit_{uploaded_file.name}.pdf",
                            mime="application/pdf",
                            use_container_width=True
                        )

                    except Exception as err:
                        st.error(f"Audit Engine Error: {err}")
        else:
            st.info("Upload a document on the left or click a sample button below to run an instant audit.")
