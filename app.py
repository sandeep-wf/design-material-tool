
import streamlit as st
import pandas as pd
import os
from datetime import date, datetime
from fpdf import FPDF
import base64
import requests
import json
import random

# Page Config
st.set_page_config(page_title="Wakefit Selector PWA", layout="centered")

# Inject Custom CSS
def local_css(file_name):
    if os.path.exists(file_name):
        with open(file_name) as f:
            st.markdown(f'<style>{f.read()}</style>', unsafe_allow_html=True)

local_css("style.css")

# Google Sheet configuration for Roaster
SHEET_ID = "12hPMROHUoKpkwbc00Z0asGd5m8D7IgoYwvAbfcICEuI"
SHEET_NAME = "Roaster"

# Load Data from Google Sheets for Roaster
@st.cache_data(ttl=600)
def load_roaster_data():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={SHEET_NAME}"
    try:
        df = pd.read_csv(url)
        df.columns = [str(col).strip().lower() for col in df.columns]
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        return df
    except Exception as e:
        st.error(f"Error fetching roaster sheet: {e}")
        return pd.DataFrame()

# Load selector data
@st.cache_data
def load_selector_data():
    path = "design-material-mapping_19_1.xlsx"
    if not os.path.exists(path): path = "/content/design-material-mapping_19_1.xlsx"
    if not os.path.exists(path):
        with pd.ExcelWriter(path) as writer:
            pd.DataFrame({'design_code': ['D001'], 'design_name': ['Sample Design'], 'published': ['YES'], 'active': ['YES']}).to_excel(writer, sheet_name="Designs", index=False)
            pd.DataFrame({'material_crm_code': ['M001', 'M002'], 'material_name': ['Sample Material 1', 'Sample Material 2'], 'price': [100.0, 150.0]}).to_excel(writer, sheet_name="Materials", index=False)
            pd.DataFrame({'design_code': ['D001', 'D001'], 'material_crm_code': ['M001', 'M002']}).to_excel(writer, sheet_name="Mapping", index=False)
    designs = pd.read_excel(path, sheet_name=0)
    materials = pd.read_excel(path, sheet_name=1)
    mapping = pd.read_excel(path, sheet_name=2)
    def clean_df(df):
        df.columns = [str(c).strip().lower().replace(' ', '_') for c in df.columns]
        return df
    designs = clean_df(designs); materials = clean_df(materials); mapping = clean_df(mapping)
    for df in [designs, mapping, materials]:
        for col in df.columns:
            if 'code' in col: df[col] = df[col].astype(str).str.strip()
    return designs, materials, mapping

try:
    df_design, df_material, df_mapping = load_selector_data()
except Exception as e:
    st.error(f"Error loading selection matrix: {e}")

# Session State Init
if "logged_in" not in st.session_state: st.session_state.logged_in = False
if "cart" not in st.session_state: st.session_state.cart = []
if "page" not in st.session_state: st.session_state.page = "design_select"
if "selected_design" not in st.session_state: st.session_state.selected_design = None
if "selected_design_name" not in st.session_state: st.session_state.selected_design_name = None
if "selected_material_id" not in st.session_state: st.session_state.selected_material_id = None
if "manual_entry_data" not in st.session_state: st.session_state.manual_entry_data = None
if "pdf_ready" not in st.session_state: st.session_state.pdf_ready = False

# Helper to format SKU
def format_sku(sku):
    sku_str = str(sku)
    if len(sku_str) > 4:
        return f"{sku_str[:-4]}<b style='color: black;'>{sku_str[-4:]}</b>"
    return f"<b style='color: black;'>{sku_str}</b>"

# Logo Display helper
def display_logo():
    try:
        with open("wakefit logo.png", "rb") as f:
            logo_base64 = base64.b64encode(f.read()).decode("utf-8")
        st.markdown(f"""<div style='position: fixed; top: 70px; right: 10px; z-index: 1001; padding: 5px; background-color: rgba(255,255,255,0.8); border-radius: 5px;'><img src='data:image/png;base64,{logo_base64}' alt='Wakefit Logo' width='80'></div>""", unsafe_allow_html=True)
    except FileNotFoundError:
        st.markdown("""<div style='position: fixed; top: 70px; right: 10px; z-index: 1001;'><img src='https://www.wakefit.co/favicon.ico' alt='Wakefit Logo' width='40'></div>""", unsafe_allow_html=True)

def display_footer():
    st.markdown("<br><hr><p style='text-align: center;'>© 2026 Wakefit. All Rights Reserved</p>", unsafe_allow_html=True)

# UI Header
def display_header():
    total_items = sum(item['qty'] for item in st.session_state.cart)
    if st.session_state.page not in ["catalog", "survey_page"] and st.session_state.logged_in:
        if st.button(f"🛒 Cart ({total_items})", key="sticky_cart_btn"):
            st.session_state.page = "cart"
            st.rerun()

# Helper to send WA OTP messages
def send_whatsapp_otp(mobile, otp_code, username):
    send_url = "https://mediaapi.smsgupshup.com/GatewayAPI/rest"
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    data = {
        'method': 'sendMessage',
        'send_to': mobile,
        'msg_type': 'HSM',
        'isHSM': 'true',
        'v': '1.1',
        'format': 'json',
        'auth_scheme': 'plain',
        'userid': '2000264220',
        'password': 'IakKOS7Ot',
        'whatsAppTemplateId': '6ea2ced9-b309-4082-b612-7cae556c7748',
        'var1': username,
        'var2': otp_code
    }
    try:
        r = requests.post(send_url, headers=headers, data=data)
        return r.status_code == 200
    except:
        return False

# --- ROUTING ---
if not st.session_state.logged_in:
    st.title("🔑 Wakefit Selector Sign In")

    login_mode = st.radio("Choose Login Method:", ["WhatsApp OTP", "Pre-Approved PIN"])

    if login_mode == "WhatsApp OTP":
        mobile_num = st.text_input("Mobile Number (91XXXXXXXXXX)", placeholder="919910223580")
        username_input = st.text_input("Your Name")
        if "sent_otp" not in st.session_state: st.session_state.sent_otp = None

        if st.session_state.sent_otp is None:
            if st.button("Request OTP"):
                if len(mobile_num) >= 10 and username_input.strip() != "":
                    generated_otp = str(random.randint(1000, 9999))
                    st.session_state.sent_otp = generated_otp
                    st.session_state.current_user = {"name": username_input.strip()}
                    if send_whatsapp_otp(mobile_num, generated_otp, username_input):
                        st.success("OTP Code sent successfully via WhatsApp!")
                    else:
                        st.error("Failed to send OTP via WhatsApp. Check API connection.")
                else:
                    st.error("Please enter a valid mobile number and user name.")
        else:
            otp_entry = st.text_input("Enter OTP Code")
            if st.button("Verify & Login"):
                if otp_entry == st.session_state.sent_otp:
                    st.session_state.logged_in = True
                    st.success("Authenticated Successfully!")
                    st.rerun()
                else:
                    st.error("Incorrect OTP code entered.")

    else:
        col_user, col_pin = st.columns(2)
        p_username = col_user.text_input("Username (Partner Name)", "")
        p_pin = col_pin.text_input("PIN", type="password")

        # Standard static pre-approved PINs mapping
        PARTNERS = {
            "rajesh": "1234", "nirmal": "1234", "akash": "5678",
            "admin": "9999", "sandeep": "1234", "harsh": "1234"
        }

        if st.button("Verify & Access Selector"):
            u_clean = p_username.strip().lower()
            if u_clean in PARTNERS and PARTNERS[u_clean] == p_pin.strip():
                st.session_state.logged_in = True
                st.session_state.current_user = {"name": p_username.strip()}
                st.success("Welcome!")
                st.rerun()
            else:
                st.error("Invalid Credentials.")
else:
    display_header()

    if st.session_state.page == "catalog":
        st.title("Catalog Collection")
        if st.button("← Back to Home"):
            st.session_state.page = "design_select"; st.rerun()
        catalogs = {
            "PVC Catalog": "https://drive.google.com/file/d/10LUyPDgujBybJlfZNyIzK5VpfKZDs5ij/view?usp=drive_link",
            "UV Sheet": "https://drive.google.com/file/d/1FxS0O_fqqt1w7Byf7Dn22DASxscPzWCb/view?usp=drive_link",
            "Charcoal": "https://drive.google.com/file/d/1nkRSJwNA1FIoLCrP9yE9BCVaV1a73Tzj/view?usp=drive_link",
            "CPC": "https://drive.google.com/file/d/1c0WObYpi0PPjRS_r4wVmpeAhxZyw0X0G/view?usp=drive_link",
            "3D Panels": "https://drive.google.com/file/d/1B5pRYLtBSZpn6dYe0TdioF2ZZ8R5Pi8B/view?usp=drive_link",
            "Designs": "https://drive.google.com/file/d/1LNeHU4vL-hTFk00yT3nexyaw5thEwqa8/view?usp=drive_link",
            "Past Work": "https://drive.google.com/file/d/11Xh3uKRSB5P6sqfWi1nqIEJyJ9ZPXBZJ/view?usp=drive_link"
        }
        for lbl, url in catalogs.items():
            col_lbl, col_btn = st.columns([3, 1])
            col_lbl.markdown(f"### {lbl}")
            col_btn.link_button("View", url=url, use_container_width=True, key=f"view_{lbl}")
            st.divider()

    elif st.session_state.page == "survey_page":
        display_logo(); st.title("📋 Roaster Survey Schedule")
        if st.button("🏠 Back to Selector Home"):
            st.session_state.page = "design_select"; st.rerun()
        c_cal, c_ref = st.columns([3, 1])
        with c_ref:
            if st.button("🔄 Refresh", use_container_width=True):
                st.cache_data.clear(); st.toast("Data Refreshed!"); st.rerun()
        with st.spinner("Loading..."):
            df_roaster = load_roaster_data()
        selected_date = c_cal.date_input("📅 Filter Date:", value=date.today())
        if not df_roaster.empty:
            filt = df_roaster[df_roaster["date"] == pd.to_datetime(selected_date)]

            # Partner Privacy logic
            current_username = st.session_state.get("current_user", {}).get("name", "").strip().lower() if isinstance(st.session_state.get("current_user"), dict) else str(st.session_state.get("current_user", "")).strip().lower()
            if current_username and "admin" not in current_username:
                partner_col = df_roaster.columns[0]
                filt = filt[filt[partner_col].astype(str).str.strip().str.lower() == current_username]

            st.markdown(f"### Surveys on {selected_date.strftime('%d-%m-%Y')} ({len(filt)} Scheduled)")
            if not filt.empty:
                display_df = pd.DataFrame()
                # Find Customer Name column
                col_cust = [c for c in df_roaster.columns if 'customer' in c.lower()]
                cust_col = col_cust[0] if col_cust else 'customer name'
                display_df['Customer Name'] = filt[cust_col] if cust_col in filt.columns else ""

                # Find Time column
                col_time = [c for c in df_roaster.columns if 'time' in c.lower()]
                time_col = col_time[0] if col_time else 'time'
                display_df['Time'] = filt[time_col] if time_col in filt.columns else ""

                # Find Phone Number column
                col_phone = [c for c in df_roaster.columns if 'phone' in c.lower() or 'mobile' in c.lower() or 'contact' in c.lower()]
                phone_col = col_phone[0] if col_phone else 'phone'
                display_df['Phone Number'] = filt[phone_col] if phone_col in filt.columns else ""

                # Find Address column
                col_addr = [c for c in df_roaster.columns if 'address' in c.lower() or 'location' in c.lower() or 'map' in c.lower()]
                addr_col = col_addr[0] if col_addr else 'address'

                def make_gmaps_url(addr):
                    if pd.isna(addr) or str(addr).strip() == "":
                        return ""
                    return f"https://www.google.com/maps/search/?api=1&query={requests.utils.quote(str(addr).strip())}"

                if addr_col in filt.columns:
                    display_df['Location'] = filt[addr_col].apply(make_gmaps_url)
                else:
                    display_df['Location'] = ""

                st.dataframe(
                    display_df,
                    column_config={
                        "Location": st.column_config.LinkColumn(
                            "Location",
                            validate="^https://.*",
                            max_chars=100,
                            display_text="Click here"
                        )
                    },
                    use_container_width=True,
                    hide_index=True
                )
            else:
                st.info("No surveys for this date.")
        display_footer()

    elif st.session_state.page == "design_select":
        display_logo(); st.title("Wakefit Selector")
        st.markdown(f"Welcome **{st.session_state.current_user['name']}**!")
        col_h1, col_h2 = st.columns(2)
        if col_h1.button("📂 View Catalogs Collection", use_container_width=True):
            st.session_state.page = "catalog"; st.rerun()
        if col_h2.button("📋 Open Roaster Survey Schedule", use_container_width=True):
            st.session_state.page = "survey_page"; st.rerun()

        st.session_state.selection_mode = st.radio("Choose Mode", ["Select a Design", "Select Material", "Manual Entry"], index=1)
        if st.session_state.selection_mode == "Select a Design":
            mask = (df_design["published"].astype(str).str.upper() == "YES") & (df_design["active"].astype(str).str.upper() == "YES")
            active_designs = df_design[mask]
            sel = st.selectbox("Choose a design", ["-- Select --"] + active_designs["design_name"].unique().tolist())
            if sel != "-- Select --":
                row = active_designs[active_designs["design_name"] == sel]
                st.session_state.selected_design = str(row["design_code"].values[0])
                st.session_state.selected_design_name = sel
                st.session_state.selected_material_id = None
                st.session_state.manual_entry_data = None
                if st.button("Next"):
                    st.session_state.page = "material_listing"; st.rerun()
        elif st.session_state.selection_mode == "Select Material":
            m_crm = "material_crm_code" if "material_crm_code" in df_material.columns else df_material.columns[0]
            search = st.text_input("Search Material", "")
            if search.strip():
                filt = df_material[df_material.apply(lambda x: search.lower() in str(x.get('material_name', '')).lower() or search.lower() in str(x.get(m_crm, '')).lower(), axis=1)]
            else:
                filt = df_material
            mat_disp = filt.apply(lambda x: f" {x.get('material_name', 'Unknown')} ({x.get(m_crm)})", axis=1).tolist()
            selected_mat_str = st.selectbox("Select from results", ["-- Select --"] + mat_disp)
            if selected_mat_str != "-- Select --":
                st.session_state.selected_material_id = selected_mat_str.split("(")[-1].strip(")")
                st.session_state.selected_design = None
                st.session_state.selected_design_name = "Single Material Selection"
                st.session_state.manual_entry_data = None
                if st.button("Next"):
                    st.session_state.page = "material_listing"; st.rerun()
        elif st.session_state.selection_mode == "Manual Entry":
            n = st.text_input("Product Name")
            c = st.text_input("Product Code")
            p = st.number_input("Product Price", min_value=0.0, step=1.0)
            if st.button("Next"):
                if n and c:
                    st.session_state.manual_entry_data = {"name": n, "code": c, "price": p}
                    st.session_state.selected_material_id = None
                    st.session_state.selected_design = None
                    st.session_state.selected_design_name = "Manual Entry Selection"
                    st.session_state.page = "material_listing"; st.rerun()
                else:
                    st.error("Please enter both Product Name and Code.")
        display_footer()

    elif st.session_state.page == "material_listing":
        display_logo()
        design_suffix = f" ({st.session_state.selected_design_name})" if st.session_state.selected_design_name else ""
        st.markdown(f"### Materials{design_suffix}", unsafe_allow_html=True)
        if st.button("← Back", key="listing_back_top"): st.session_state.page = "design_select"; st.rerun()
        m_crm_col = "material_crm_code" if "material_crm_code" in df_material.columns else df_material.columns[0]

        if st.session_state.manual_entry_data:
            listing = pd.DataFrame([st.session_state.manual_entry_data])
            m_crm_col = "code"
            m_name_col = "name"
            m_price_col = "price"
        elif st.session_state.selected_material_id:
            listing = df_material[df_material[m_crm_col].astype(str) == st.session_state.selected_material_id]
            m_name_col, m_price_col = "material_name", "price"
        else:
            target_design = st.session_state.selected_design
            m_code_col = "material_code" if "material_code" in df_mapping.columns else "material_crm_code"
            mapped_codes = df_mapping[df_mapping["design_code"] == target_design][m_code_col].unique().tolist()
            listing = df_material[df_material[m_crm_col].isin(mapped_codes)]
            m_name_col, m_price_col = "material_name", "price"

        if listing.empty:
            st.warning("No materials found.")
        else:
            for i, row in listing.iterrows():
                m_name = str(row.get(m_name_col, "Unknown"))
                price = row.get(m_price_col, 0); m_id = row.get(m_crm_col)
                formatted_id = format_sku(m_id)
                with st.container():
                    st.markdown(f"<div class='card material-card'><b>{m_name}</b><br>Code: {formatted_id}<br>Price: ₹{price}</div>", unsafe_allow_html=True)
                    is_u_trim = "wall u trim" in m_name.lower()
                    is_t_trim = "wall t trim" in m_name.lower()
                    is_bidding = "wall bidding" in m_name.lower()
                    sel_attr1, sel_attr2 = "", ""
                    if is_u_trim or is_t_trim:
                        col_attr1, col_attr2 = st.columns(2)
                        sel_attr1 = col_attr1.selectbox(f"Color", ["Gold", "Black", "Rose gold"], key=f"trim_color_{i}")
                        if is_u_trim:
                            sel_attr2 = col_attr2.selectbox(f"Size", ["10mm", "12mm", "15mm", "20mm"], key=f"trim_size_{i}")
                        else:
                            sel_attr2 = col_attr2.selectbox(f"Size", ["T6", "T8", "T12"], key=f"trim_size_{i}")
                    elif is_bidding:
                        col_attr1 = st.columns(1)[0]
                        sel_attr1 = col_attr1.selectbox(f"Color", ["Gold", "Rose Gold", "Silver", "Champagne", "Black charcoal"], key=f"bid_color_{i}")

                    col_qty, col_add = st.columns([1, 1])
                    qty = col_qty.number_input("Qty", min_value=1, value=1, step=1, key=f"qty_{i}")
                    if col_add.button("🛒 Add to Cart", key=f"add_{i}", use_container_width=True):
                        st.session_state.cart.append({
                            "id": m_id, "name": m_name, "price": float(price), "qty": int(qty),
                            "attr1": sel_attr1, "attr2": sel_attr2
                        })
                        st.toast(f"Added {m_name} to Cart!")
                        st.rerun()
                st.markdown("<hr style='margin: 10px 0;'>", unsafe_allow_html=True)
        display_footer()

    elif st.session_state.page == "cart":
        st.title("🛒 Your Selected Materials")
        if st.button("← Back to List"): st.session_state.page = "material_listing"; st.rerun()

        if not st.session_state.cart:
            st.info("Your cart is empty.")
        else:
            total_sum = 0.0
            for idx, item in enumerate(st.session_state.cart):
                with st.container():
                    col_det, col_del = st.columns([3, 1])
                    subtotal = item['price'] * item['qty']
                    total_sum += subtotal
                    opt_attrs = ""
                    if item.get("attr1") or item.get("attr2"):
                        opt_attrs = f"<br><span style='font-size:12px; color:gray;'>Attrs: {item.get('attr1', '')} {item.get('attr2', '')}</span>"
                    col_det.markdown(f"**{item['name']}** (Code: {item['id']}){opt_attrs}<br>₹{item['price']} x {item['qty']} = **₹{subtotal:.2f}**", unsafe_allow_html=True)
                    if col_del.button("❌", key=f"del_{idx}"):
                        st.session_state.cart.pop(idx)
                        st.rerun()
                st.markdown("<hr>", unsafe_allow_html=True)

            st.markdown(f"### Total Summary: **₹{total_sum:.2f}**")

            # PDF Generation Metadata
            st.markdown("### Customer & Proposal Details")
            c_name = st.text_input("Customer Name", "Valued Customer")
            c_phone = st.text_input("Customer Contact Number", "")
            c_address = st.text_input("Site Address", "")
            lead_id = st.text_input("Lead ID / Reference ID", "")
            remarks = st.text_area("Remarks / Notes", "")

            # PDF Generator Function
            def generate_estimate_pdf(cart, c_name, c_phone, c_address, lead_id, remarks, partner_name):
                pdf = FPDF()
                pdf.add_page()
                pdf.set_font("Helvetica", 'B', 16)
                pdf.cell(0, 10, "WAKEFIT PROPOSAL / SELECTION ESTIMATE", ln=True, align='C')
                pdf.ln(10)
                pdf.set_font("Helvetica", '', 10)
                pdf.cell(100, 6, f"Customer Name: {c_name}", ln=False)
                pdf.cell(0, 6, f"Date: {date.today().strftime('%d-%m-%Y')}", ln=True)
                pdf.cell(100, 6, f"Contact: {c_phone}", ln=False)
                pdf.cell(0, 6, f"Partner Name: {partner_name}", ln=True)
                if lead_id: pdf.cell(0, 6, f"Lead ID: {lead_id}", ln=True)
                if c_address: pdf.cell(0, 6, f"Site Address: {c_address}", ln=True)
                pdf.ln(10)

                # Materials Table Headers
                pdf.set_font("Helvetica", 'B', 10)
                pdf.cell(100, 8, "Material Name", border=1)
                pdf.cell(20, 8, "Price", border=1, align='C')
                pdf.cell(20, 8, "Qty", border=1, align='C')
                pdf.cell(40, 8, "Subtotal", border=1, align='R')
                pdf.ln()

                pdf.set_font("Helvetica", '', 9)
                grand_total = 0.0
                for item in cart:
                    disp_name = item['name']
                    if item.get("attr1") or item.get("attr2"):
                        disp_name += f" ({item.get('attr1', '')} {item.get('attr2', '')})"
                    curr_sub = item['price'] * item['qty']
                    grand_total += curr_sub
                    x_start = pdf.get_x(); y_start = pdf.get_y()
                    pdf.multi_cell(100, 6, f"{disp_name}\nCode: {item['id']}", border=1)
                    y_end = pdf.get_y()
                    row_height = y_end - y_start
                    pdf.set_xy(x_start + 100, y_start)
                    pdf.cell(20, row_height, f"Rs.{item['price']:.2f}", border=1, align='C')
                    pdf.cell(20, row_height, str(item['qty']), border=1, align='C')
                    pdf.cell(40, row_height, f"Rs.{curr_sub:.2f}", border=1, align='R')
                    pdf.ln()

                # Grand Total Row
                pdf.set_font("Helvetica", 'B', 10)
                pdf.cell(140, 8, "Grand Total", border=1, align='L')
                pdf.cell(40, 8, f"Rs.{grand_total:.2f}", border=1, align='R')
                pdf.ln(12)

                if remarks.strip():
                    pdf.set_font("Helvetica", 'I', 9)
                    pdf.cell(0, 5, "Remarks / Dynamic Notes:", ln=True)
                    pdf.multi_cell(0, 5, remarks, border=0)

                pdf.set_font("Helvetica", '', 8)
                pdf.ln(15)
                pdf.cell(0, 4, "* This is an indicative selection summary and estimation only.", ln=True, align='C')
                pdf.cell(0, 4, "* Final invoice details may vary based on exact measurements.", ln=True, align='C')
                return pdf.output(dest='S')

            partner_lbl = st.session_state.current_user['name'] if 'current_user' in st.session_state else "Agent"
            pdf_bytes = generate_estimate_pdf(st.session_state.cart, c_name, c_phone, c_address, lead_id, remarks, partner_lbl)
            st.download_button(
                label="📥 Download Selection PDF Estimate",
                data=pdf_bytes,
                file_name=f"wakefit_selection_estimate_{date.today().strftime('%Y%m%d')}.pdf",
                mime="application/pdf",
                use_container_width=True
            )
        display_footer()
