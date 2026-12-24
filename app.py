import streamlit as st
import pandas as pd
import os
import random
from datetime import date, datetime, timedelta
from fpdf import FPDF
import base64
import requests

# Page Config
st.set_page_config(page_title="Wakefit PWA", layout="centered")

# Inject Custom CSS
def local_css(file_name):
    if os.path.exists(file_name):
        with open(file_name) as f:
            st.markdown(f'<style>{f.read()}</style>', unsafe_allow_html=True)

local_css("style.css")

# User Directories
ADMIN_USERS = [
    {"name": "Sandeep", "mobile": "9910223580"},
    {"name": "Divya", "mobile": "7985919505"}
]

PARTNER_USERS = [
    {"name": "Rajesh", "mobile": "7004410943"},
    {"name": "Akash", "mobile": "8738098506"}
]

ALL_USERS = ADMIN_USERS + PARTNER_USERS

# Google Sheet export configurations
SHEET_ID = "12hPMROHUoKpkwbc00Z0asGd5m8D7IgoYwvAbfcICEuI"
SHEET_NAME = "Roaster"

# Load Data from Google Sheets
@st.cache_data(ttl=600)
def load_roaster_data():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={SHEET_NAME}"
    try:
        df = pd.read_csv(url)
        df.columns = [str(col).strip().lower() for col in df.columns]
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        return df
    except Exception as e:
        st.error(f"Error fetching sheet: {e}")
        return pd.DataFrame()

# Load selector data
@st.cache_data
def load_selector_data():
    path = "design-material-mapping_19_1.xlsx"
    if not os.path.exists(path):
        path = "/content/design-material-mapping_19_1.xlsx"
    if not os.path.exists(path):
        st.warning("Local mapping file not found. Creating a fresh fallback spreadsheet.")
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            pd.DataFrame({"design_code": ["D001"], "design_name": ["Sample Design"], "published": ["YES"], "active": ["YES"]}).to_excel(writer, sheet_name="Designs", index=False)
            pd.DataFrame({"material_crm_code": ["M001", "M002"], "material_name": ["Sample Material 1", "Sample Material 2"], "price": [100.0, 150.0]}).to_excel(writer, sheet_name="Materials", index=False)
            pd.DataFrame({"design_code": ["D001"], "material_crm_code": ["M001"]}).to_excel(writer, sheet_name="Mapping", index=False)

    designs = pd.read_excel(path, sheet_name=0)
    materials = pd.read_excel(path, sheet_name=1)
    mapping = pd.read_excel(path, sheet_name=2)

    def clean_df(df):
        df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
        return df

    designs = clean_df(designs); materials = clean_df(materials); mapping = clean_df(mapping)
    for df in [designs, mapping, materials]:
        for col in df.columns:
            if "code" in col: df[col] = df[col].astype(str).str.strip()
    return designs, materials, mapping

try:
    df_design, df_material, df_mapping = load_selector_data()
except Exception as e:
    st.error(f"Error loading configuration file: {e}")

# Session State Init
if "cart" not in st.session_state: st.session_state.cart = []
if "page" not in st.session_state: st.session_state.page = "design_select"
if "selected_design" not in st.session_state: st.session_state.selected_design = None
if "selected_design_name" not in st.session_state: st.session_state.selected_design_name = None
if "selected_material_id" not in st.session_state: st.session_state.selected_material_id = None
if "login_authenticated" not in st.session_state: st.session_state.login_authenticated = False
if "login_timestamp" not in st.session_state: st.session_state.login_timestamp = None
if "current_user" not in st.session_state: st.session_state.current_user = None
if "generated_otp" not in st.session_state: st.session_state.generated_otp = None
if "otp_sent_to" not in st.session_state: st.session_state.otp_sent_to = None

# Check login validity (30 minutes session lifecycle)
if st.session_state.login_authenticated and st.session_state.login_timestamp:
    elapsed = datetime.now() - st.session_state.login_timestamp
    if elapsed > timedelta(minutes=30):
        st.session_state.login_authenticated = False
        st.session_state.login_timestamp = None
        st.session_state.current_user = None
        st.warning("Your session has expired. Please log in again.")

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

# Helper to send WA messages
def send_whatsapp_otp(mobile, otp_code, username):
    send_url = "https://mediaapi.smsgupshup.com/GatewayAPI/rest"
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    data = {
        'method': 'SENDMEDIAMESSAGE',
        'send_to': mobile,
        'msg_type': 'TEXT',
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
        r2 = requests.post(send_url, headers=headers, data=data)
        return r2.status_code == 200
    except Exception as e:
        st.error(f"WhatsApp API Error: {e}")
        return False

# --- LOGIN SCREEN PANEL ---
if not st.session_state.login_authenticated:
    display_logo()
    st.title("🔒 Wakefit Portal Authentication")
    st.markdown("### Enter your registered mobile number to receive a secure OTP.")
    
    input_mobile = st.text_input("Mobile Number", max_chars=10, key="login_mobile", placeholder="99102XXXXX")
    
    if st.button("Send OTP", use_container_width=True):
        target_user = next((u for u in ALL_USERS if u["mobile"] == input_mobile.strip()), None)
        if target_user:
            otp_code = str(random.randint(1000, 9999))
            st.session_state.generated_otp = otp_code
            st.session_state.otp_sent_to = target_user
            
            with st.spinner("Sending secure OTP via WhatsApp..."):
                success = send_whatsapp_otp(target_user["mobile"], otp_code, target_user["name"])
                if success:
                    st.success(f"OTP successfully dispatched to {target_user['name']}!")
                else:
                    st.warning(f"WhatsApp API transmission failed. [Dev Mode Bypass] Your OTP code is: {otp_code}")
        else:
            st.error("Not authorized. Your mobile number is not mapped to any administrator or partner profile.")

    if st.session_state.otp_sent_to:
        st.write("--- ")
        entered_otp = st.text_input("Enter 4-Digit OTP", max_chars=4, key="entered_otp")
        if st.button("Validate & Login", use_container_width=True):
            if entered_otp.strip() == st.session_state.generated_otp:
                st.session_state.login_authenticated = True
                st.session_state.login_timestamp = datetime.now()
                st.session_state.current_user = st.session_state.otp_sent_to
                st.session_state.otp_sent_to = None
                st.session_state.generated_otp = None
                st.toast(f"Welcome back, {st.session_state.current_user['name']}!")
                st.rerun()
            else:
                st.error("Incorrect OTP value entered. Please try again.")
    display_footer()
    st.stop()

# UI Header
def display_header():
    total_items = sum(item["qty"] for item in st.session_state.cart)
    st.markdown(f"<div style='padding-bottom:10px;text-align:right;font-size:14px;color:#1A237E;'>Signed in as: <b>{st.session_state.current_user['name']}</b></div>", unsafe_allow_html=True)
    if st.session_state.page not in ["catalog", "survey_page"]:
        if st.button(f"🛒 Cart ({total_items})", key="sticky_cart_btn"):
            st.session_state.page = "cart"
            st.rerun()

display_header()

# --- ROUTING ---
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
        st.markdown(f"### Surveys on {selected_date.strftime('%d-%m-%Y')} ({len(filt)} Scheduled)")
        if not filt.empty:
            cols = [c for c in ["cp name", "customer name", "address", "pincode", "time"] if c in df_roaster.columns]
            st.dataframe(filt[cols], use_container_width=True, hide_index=True)
        else:
            st.info("No surveys for this date.")
    display_footer()

elif st.session_state.page == "design_select":
    display_logo(); st.title("Wakefit Selector")
    st.markdown(f"### Welcome **{st.session_state.current_user['name']}**!")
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
    if st.button("← Back", key="listing_back_top"): 
        st.session_state.page = "design_select"; st.rerun()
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
                        sel_attr2 = col_attr2.selectbox(f"Size", ["6mm", "12mm", "18mm"], key=f"trim_size_{i}")
                elif is_bidding:
                    col_attr1, col_attr2 = st.columns(2)
                    sel_attr1 = col_attr1.selectbox(f"Material", ["WPC", "PVC"], key=f"bid_mat_{i}")
                    num_options = [f"{x:02d}" for x in range(1, 16)]
                    sel_attr2 = col_attr2.selectbox(f"Number", num_options, key=f"bid_num_{i}")
                c_qty, c_add = st.columns([1, 2])
                qty = c_qty.number_input("Qty", min_value=1, value=1, key=f"qty_{i}")
                if c_add.button("Add to Cart", key=f"add_{i}"):
                    if is_u_trim or is_t_trim or is_bidding:
                        item_name_final = f"{m_name.title()} {sel_attr1} {sel_attr2}"
                    else:
                        item_name_final = m_name
                    found = False
                    for item in st.session_state.cart:
                        if item["id"] == m_id and item["name"] == item_name_final:
                            item["qty"] += qty; found = True; break
                    if not found:
                        st.session_state.cart.append({"name": item_name_final, "qty": qty, "id": m_id, "price": float(price)})
                    st.toast("Added!")
        st.divider()
        if st.button("View Cart 🛒", key="view_cart_bottom"): st.session_state.page = "cart"; st.rerun()
        if st.button("← Back", key="listing_back_bottom"): st.session_state.page = "design_select"; st.rerun()
    display_footer()

elif st.session_state.page == "cart":
    display_logo(); st.title("Your Cart")
    customer_name = st.text_input("Customer Name", key="customer_name_input")
    phone_number = st.text_input("Phone number:", key="phone_number_input", placeholder="919XXXXXXXXX")
    partner_name = st.selectbox("Select Partner", ["Rajesh", "Nirmal"], key="partner_name_select")
    special_remarks = st.text_area("Special Remarks", key="special_remarks_input")

    if not st.session_state.cart:
        st.info("Your cart is empty.")
        if st.button("Back"): st.session_state.page = "design_select"; st.rerun()
    else: 
        grand_total = 0
        for i, item in enumerate(st.session_state.cart):
            item_total = item["price"] * item["qty"]; grand_total += item_total
            formatted_id = format_sku(item['id'])
            with st.container():
                col_txt, col_edit = st.columns([3, 1])
                col_txt.markdown(f"""
                <div style='background-color: #f9f9f9; padding: 10px; border-radius: 5px; margin-bottom: 10px; border-left: 5px solid #1A237E;'>
                    <b>{item['name']}</b><br>
                    <small>SKU: {formatted_id}</small><br>
                    <span>₹{item['price']} x {item['qty']} = <b>₹{item_total:,.2f}</b></span>
                </div>
                """, unsafe_allow_html=True)
                new_qty = col_edit.number_input("Qty", min_value=0, value=item["qty"], key=f"edit_{i}")
                if new_qty != item["qty"]:
                    if new_qty == 0:
                        st.session_state.cart.pop(i)
                    else:
                        st.session_state.cart[i]["qty"] = new_qty
                    st.rerun()
        st.divider()
        dp = st.number_input("Discount %", 0.0, 100.0, value=None, placeholder="0.0", step=0.1);
        dp_val = dp if dp is not None else 0.0
        da = (grand_total * dp_val) / 100
        delivery_charge = 1000
        ft = grand_total - da + delivery_charge
        st.markdown(f"### Total (incl. ₹1000 delivery): ₹{ft:,.2f}")
        uploaded_file = st.file_uploader("Hand Made Design Image", type=["png", "jpg", "jpeg"])
        if uploaded_file:
            st.image(uploaded_file, caption="Uploaded Design Preview", use_container_width=True)
        col_clr, col_prnt = st.columns(2)
        if col_clr.button("🗑️ Clear Cart", type="primary", use_container_width=True): st.session_state.cart = []; st.rerun()

        if col_prnt.button("🖨️ Print PDF", use_container_width=True):
            pdf = FPDF(); pdf.add_page(); pdf.image('wakefit logo.png', x=175, y=10, w=25)
            pdf.set_font("Arial", "B", 16); pdf.set_xy(30, 15); pdf.cell(0, 10, "Wakefit Quotation", 0, 1, "C"); pdf.ln(5)
            pdf.set_font("Arial", "", 12);
            pdf.cell(190, 10, f"Customer Name: {customer_name}", 0, 1)
            if phone_number:
                pdf.cell(190, 10, f"Phone: {phone_number}", 0, 1)
            pdf.cell(190, 10, f"Partner: {partner_name}", 0, 1)
            pdf.cell(190, 10, f"Design: {st.session_state.selected_design_name}", 0, 1)
            curr_date = date.today().strftime('%d-%m-%Y')
            pdf.cell(190, 10, f"Date: {curr_date}", 0, 1)
            pdf.multi_cell(190, 10, f"Remarks: {special_remarks}"); pdf.ln(5)

            def draw_header(p):
                p.set_font("Arial", "B", 12)
                p.cell(100, 10, "Product (Code)", 1); p.cell(20, 10, "Qty", 1, 0, "C"); p.cell(35, 10, "Price", 1, 0, "C"); p.cell(35, 10, "Total", 1, 1, "C")
                p.set_font("Arial", "", 10)

            draw_header(pdf)
            for item in st.session_state.cart:
                if pdf.get_y() > 250: pdf.add_page(); draw_header(pdf)
                y_pre = pdf.get_y(); pdf.multi_cell(100, 10, f"{item['name']} ({item['id']})", 1); rh = pdf.get_y() - y_pre
                pdf.set_xy(110, y_pre); pdf.cell(20, rh, str(item['qty']), 1, 0, "C"); pdf.cell(35, rh, f"Rs.{item['price']}", 1, 0, "C"); pdf.cell(35, rh, f"Rs.{item['price']*item['qty']}", 1, 1, "C")

            if pdf.get_y() > 230: pdf.add_page()
            pdf.set_font("Arial", "B", 12); pdf.cell(155, 10, "Items Subtotal", 1, 0, "R"); pdf.cell(35, 10, f"Rs.{grand_total:,.2f}", 1, 1, "C")
            if dp_val > 0:
                pdf.set_font("Arial", "", 10); pdf.cell(155, 10, f"Discount ({dp_val}%) ", 1, 0, "R"); pdf.cell(35, 10, f"- Rs.{da:,.2f}", 1, 1, "C")
            pdf.set_font("Arial", "", 10); pdf.cell(155, 10, "Delivery Charges", 1, 0, "R"); pdf.cell(35, 10, f"Rs.{delivery_charge:,.2f}", 1, 1, "C")
            pdf.set_font("Arial", "B", 12); pdf.cell(155, 10, "Final Amount", 1, 0, "R"); pdf.cell(35, 10, f"Rs.{ft:,.2f}", 1, 1, "C")

            pdf.ln(5); pdf.set_font("Arial", "B", 11); pdf.cell(190, 10, "Disclaimer:", 0, 1)
            pdf.set_font("Arial", "", 10)
            disclaimer_txt = ["1: It is not an invoice, Invoice will be shared after payment and installation.", "2: The quotes shared are valid for 15 days.", "3: Discount is valid only for 3 days.", "4: Please reach out to us on whatsapp at +91-9071079479 for the installation or any customer query"]
            for point in disclaimer_txt:
                if pdf.get_y() > 270: pdf.add_page()
                pdf.multi_cell(190, 7, point)

            if uploaded_file:
                if pdf.get_y() > 180: pdf.add_page()
                ext = uploaded_file.name.split('.')[-1]
                tp = f"temp_design.{ext}"
                with open(tp, "wb") as f: f.write(uploaded_file.getbuffer())
                pdf.ln(5); pdf.cell(190, 10, "Hand Made Design:", 0, 1); pdf.image(tp, x=10, w=100)

            pdf.set_y(-20); pdf.set_font("Arial", "", 8); pdf.cell(190, 10, "© 2026 Wakefit. All Rights Reserved", 0, 0, "C")
            local_pdf_path = "quotation.pdf"
            pdf.output(local_pdf_path)
            b64 = base64.b64encode(open(local_pdf_path, "rb").read()).decode('latin-1')

            clean_cust = customer_name.replace(' ', '_').strip() if customer_name else "Customer"
            clean_partner = partner_name.replace(' ', '_').strip() if partner_name else "Partner"
            filename = f"{clean_cust}_{clean_partner}_{curr_date}.pdf"

            st.session_state.pdf_ready = True
            st.session_state.pdf_b64 = b64
            st.session_state.pdf_filename = filename
            st.session_state.pdf_customer_name = customer_name
            st.session_state.final_amount_val = f"{ft:,.2f}"
            st.rerun()

        if st.session_state.get("pdf_ready"):
            href = f'<a href="data:application/octet-stream;base64,{st.session_state.pdf_b64}" download="{st.session_state.pdf_filename}"><button style="width:100%; padding:10px; background-color:#1A237E; color:white; border:none; border-radius:8px; margin-bottom:10px;">Download Quotation</button></a>'
            st.markdown(href, unsafe_allow_html=True)

            if st.button("Share on Whatsapp", use_container_width=True):
                if not phone_number:
                    st.error("Please enter a phone number.")
                else:
                    with st.spinner("Sharing quotation..."):
                        try:
                            upload_url = "https://media.smsgupshup.com/GatewayAPI/rest"
                            payload = {
                                'method': 'UploadMedia',
                                'media_type': 'document',
                                'v': '1.1',
                                'format': 'json',
                                'auth_scheme': 'plain',
                                'userid': '2000264220',
                                'password': 'IakKOS7Ot'
                            }
                            files = [('media_file', ('quotation.pdf', open('quotation.pdf', 'rb'), 'application/pdf'))]
                            r1 = requests.post(upload_url, data=payload, files=files)
                            res1 = r1.json()

                            if res1.get("response", {}).get("status") == "success":
                                media_id = res1["response"]["id"]
                                send_url = "https://mediaapi.smsgupshup.com/GatewayAPI/rest"
                                headers = {'Content-Type': 'application/x-www-form-urlencoded'}
                                data = {
                                    'method': 'SENDMEDIAMESSAGE',
                                    'send_to': phone_number,
                                    'msg_type': 'DOCUMENT',
                                    'isHSM': 'true',
                                    'v': '1.1',
                                    'format': 'json',
                                    'auth_scheme': 'plain',
                                    'userid': '2000264220',
                                    'password': 'IakKOS7Ot',
                                    'media_id': media_id,
                                    'filename': 'Wakefit Wall Makeover Quotation.pdf',
                                    'whatsAppTemplateId': '2216484149134300',
                                    'var1': st.session_state.pdf_customer_name,
                                    'var2': st.session_state.final_amount_val
                                }
                                r2 = requests.post(send_url, headers=headers, data=data)
                                if r2.status_code == 200:
                                    st.success("Shared successfully on WhatsApp!")
                                else:
                                    st.error(f"Failed to send message: {r2.text}")
                            else:
                                st.error("Media upload failed.")
                        except Exception as e:
                            st.error(f"An error occurred: {e}")
        if st.button("🏠 Back to Design Select"):
            st.session_state.page = "design_select"
            st.session_state.pdf_ready = False
            st.rerun()
    display_footer()
