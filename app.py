
import streamlit as st
import pandas as pd
import os
from datetime import date, datetime
from fpdf import FPDF
import base64
import requests
import json
import random
import pymysql

# Page Config
st.set_page_config(page_title="Wakefit Selector PWA", layout="centered")

# Inject Custom CSS
def local_css(file_name):
    if os.path.exists(file_name):
        with open(file_name) as f:
            st.markdown(f'<style>{f.read()}</style>', unsafe_allow_html=True)

local_css("style.css")

# TiDB Cloud Database Connection helper configured with provided details
def get_tidb_connection():
    try:
        return pymysql.connect(
            host=st.secrets.get("tidb_host", "gateway01.ap-northeast-1.prod.aws.tidbcloud.com"),
            port=int(st.secrets.get("tidb_port", 4000)),
            user=st.secrets.get("tidb_user", "2pAcHL6oD55tFZH.root"),
            password=st.secrets.get("tidb_password", "nwAXKbDcQ1NYvJxt"),
            database=st.secrets.get("tidb_db", "test"), # Changed default from 'sys' to 'test' to permit table creation privileges
            ssl_verify_cert=True,
            ssl_verify_identity=True,
            cursorclass=pymysql.cursors.DictCursor
        )
    except Exception as e:
        st.error(f"TiDB Connection Error: {e}")
        return None

# Ensure surveys schema exists in TiDB Cloud
def init_db_schema():
    conn = get_tidb_connection()
    if conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS roaster_surveys (
                    survey_id VARCHAR(100) PRIMARY KEY,
                    cp_name VARCHAR(100),
                    customer_name VARCHAR(100),
                    customer_mobile VARCHAR(20),
                    scheduled_time VARCHAR(50),
                    scheduled_date DATE,
                    address TEXT,
                    status VARCHAR(50) DEFAULT 'Booked',
                    verification_photo_url TEXT,
                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
        conn.close()

init_db_schema()

# Helper to write status updates back to TiDB Cloud
def update_survey_status_in_tidb(survey_id, status, photo_url=None):
    conn = get_tidb_connection()
    if conn:
        with conn.cursor() as cursor:
            if photo_url:
                cursor.execute(
                    "UPDATE roaster_surveys SET status=%s, verification_photo_url=%s WHERE survey_id=%s",
                    (status, photo_url, survey_id)
                )
            else:
                cursor.execute(
                    "UPDATE roaster_surveys SET status=%s WHERE survey_id=%s",
                    (status, survey_id)
                )
            conn.commit()
        conn.close()
        st.toast(f"Status successfully synced to TiDB: {status}!")

# Sync Sheets with TiDB on Read
def sync_sheets_to_tidb(df):
    conn = get_tidb_connection()
    if not conn or df.empty:
        return df

    col_cust = [c for c in df.columns if 'customer' in c.lower()]
    cust_col = col_cust[0] if col_cust else 'customer name'
    col_phone = [c for c in df.columns if any(x in c.lower() for x in ['phone', 'mobile', 'contact'])]
    phone_col = col_phone[0] if col_phone else 'phone'
    col_time = [c for c in df.columns if 'time' in c.lower()]
    time_col = col_time[0] if col_time else 'time'
    col_addr = [c for c in df.columns if any(x in c.lower() for x in ['address', 'location', 'map'])]
    addr_col = col_addr[0] if col_addr else 'address'
    partner_col = df.columns[0]

    with conn.cursor() as cursor:
        for idx, row in df.iterrows():
            c_name = str(row.get(cust_col, 'N/A'))
            c_phone = str(row.get(phone_col, 'N/A'))
            c_time = str(row.get(time_col, 'N/A'))
            c_addr = str(row.get(addr_col, ''))
            c_date = row['date'].strftime('%Y-%m-%d') if pd.notnull(row['date']) else None
            sheet_status = str(row.get('status', 'Booked')).strip()
            cp_name = str(row.get(partner_col, ''))

            survey_id = f"{c_phone}_{c_date}_{c_time.replace(' ', '')}"

            cursor.execute("SELECT status, verification_photo_url FROM roaster_surveys WHERE survey_id=%s", (survey_id,))
            result = cursor.fetchone()

            if not result:
                cursor.execute("""
                    INSERT INTO roaster_surveys (survey_id, cp_name, customer_name, customer_mobile, scheduled_time, scheduled_date, address, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """, (survey_id, cp_name, c_name, c_phone, c_time, c_date, c_addr, sheet_status))
            else:
                df.at[idx, 'status'] = result['status']
                if 'verification_photo_url' in df.columns:
                    df.at[idx, 'verification_photo_url'] = result['verification_photo_url']

        conn.commit()
    conn.close()
    return df

SHEET_ID = "12hPMROHUoKpkwbc00Z0asGd5m8D7IgoYwvAbfcICEuI"
SHEET_NAME = "Roaster"

@st.cache_data(ttl=60)
def load_roaster_data():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={SHEET_NAME}"
    try:
        df = pd.read_csv(url)
        df.columns = [str(col).strip().lower() for col in df.columns]
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = sync_sheets_to_tidb(df)
        return df
    except Exception as e:
        st.error(f"Error fetching roaster sheet: {e}")
        return pd.DataFrame()

@st.cache_data
def load_selector_data():
    path = "design-material-mapping_19_1.xlsx"
    if not os.path.exists(path): path = "/content/design-material-mapping_19_1.xlsx"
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

if "logged_in" not in st.session_state: st.session_state.logged_in = False
if "cart" not in st.session_state: st.session_state.cart = []
if "page" not in st.session_state: st.session_state.page = "design_select"
if "selected_design" not in st.session_state: st.session_state.selected_design = None
if "selected_design_name" not in st.session_state: st.session_state.selected_design_name = None
if "selected_material_id" not in st.session_state: st.session_state.selected_material_id = None
if "manual_entry_data" not in st.session_state: st.session_state.manual_entry_data = None
if "pdf_ready" not in st.session_state: st.session_state.pdf_ready = False

def format_sku(sku):
    sku_str = str(sku)
    if len(sku_str) > 4:
        return f"{sku_str[:-4]}<b style=\'color: black;\'>{sku_str[-4:]}</b>"
    return f"<b style=\'color: black;\'>{sku_str}</b>"

def display_logo():
    try:
        with open("wakefit logo.png", "rb") as f:
            logo_base64 = base64.b64encode(f.read()).decode("utf-8")
        st.markdown(f"""<div style=\'position: fixed; top: 70px; right: 10px; z-index: 1001; padding: 5px; background-color: rgba(255,255,255,0.8); border-radius: 5px;\'><img src=\'data:image/png;base64,{logo_base64}\' alt=\'Wakefit Logo\' width=\'80\'></div>""", unsafe_allow_html=True)
    except FileNotFoundError:
        st.markdown("""<div style=\'position: fixed; top: 70px; right: 10px; z-index: 1001;\'><img src=\'https://www.wakefit.co/favicon.ico\' alt=\'Wakefit Logo\' width=\'40\'></div>""", unsafe_allow_html=True)

def display_footer():
    st.markdown("<br><hr><p style=\'text-align: center;\'>© 2026 Wakefit. All Rights Reserved</p>", unsafe_allow_html=True)

def display_header():
    total_items = sum(item[\'qty\'] for item in st.session_state.cart)
    if st.session_state.page not in ["catalog", "survey_page"] and st.session_state.logged_in:
        if st.button(f"🛒 Cart ({total_items})", key="sticky_cart_btn"):
            st.session_state.page = "cart"
            st.rerun()

def send_whatsapp_otp(mobile, otp_code, username):
    send_url = "https://mediaapi.smsgupshup.com/GatewayAPI/rest"
    headers = {\'Content-Type\': \'application/x-www-form-urlencoded\'}
    data = {
        \'method\': \'sendMessage\',
        \'send_to\': mobile,
        \'msg_type\': \'HSM\',
        \'isHSM\': \'true\',
        \'v\': \'1.1\',
        \'format\': \'json\',
        \'auth_scheme\': \'plain\',
        \'userid\': \'2000264220\',
        \'password\': \'IakKOS7Ot\',
        \'whatsAppTemplateId\': \'6ea2ced9-b309-4082-b612-7cae556c7748\',
        \'var1\': username,
        \'var2\': otp_code
    }
    try:
        r = requests.post(send_url, headers=headers, data=data)
        return r.status_code == 200
    except:
        return False

if not st.session_state.logged_in:
    st.title("🔑 Wakefit Selector Sign In")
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
            current_username = st.session_state.get("current_user", {}).get("name", "").strip().lower() if isinstance(st.session_state.get("current_user"), dict) else str(st.session_state.get("current_user", "")).strip().lower()
            if current_username and "admin" not in current_username:
                partner_col = df_roaster.columns[0]
                filt = filt[filt[partner_col].astype(str).str.strip().str.lower() == current_username]
            st.markdown(f"### Surveys on {selected_date.strftime(\'%d-%m-%Y\')} ({len(filt)} Scheduled)")
            if not filt.empty:
                col_cust = [c for c in df_roaster.columns if \'customer\' in c.lower()]
                cust_col = col_cust[0] if col_cust else \'customer name\'
                col_phone = [c for c in df_roaster.columns if any(x in c.lower() for x in [\'phone\', \'mobile\', \'contact\'])]
                phone_col = col_phone[0] if col_phone else \'phone\'
                col_time = [c for c in df_roaster.columns if \'time\' in c.lower()]
                time_col = col_time[0] if col_time else \'time\'
                col_addr = [c for c in df_roaster.columns if any(x in c.lower() for x in [\'address\', \'location\', \'map\'])]
                addr_col = col_addr[0] if col_addr else \'address\'
                for idx_row, row in filt.iterrows():
                    c_name = row.get(cust_col, \'N/A\')
                    c_phone = str(row.get(phone_col, \'N/A\'))
                    c_time = row.get(time_col, \'N/A\')
                    c_addr = row.get(addr_col, \'\')
                    sheet_status = str(row.get(\'status\', \'Booked\')).strip()
                    c_date_str = row[\'date\'].strftime(\'%Y-%m-%d\') if pd.notnull(row[\'date\']) else \'\'
                    survey_id = f"{c_phone}_{c_date_str}_{c_time.replace(\' \', \'\')}"
                    with st.container():
                        card_html = f"<div class=\'card material-card\' style=\'border-left: 5px solid #1A237E; padding: 12px; margin-bottom: 5px;\'><b>Customer Name:</b> {c_name}<br><b>Mobile:</b> {c_phone}<br><b>Scheduled Time:</b> {c_time}</div>"
                        st.markdown(card_html, unsafe_allow_html=True)
                        col_maps, col_stat = st.columns([1, 2])
                        if c_addr:
                            encoded_addr = requests.utils.quote(str(c_addr).strip())
                            maps_url = f"https://www.google.com/maps/search/?api=1&query={encoded_addr}"
                            col_maps.link_button("📍 Open Maps", url=maps_url, use_container_width=True)
                        else:
                            col_maps.button("📍 No Location", disabled=True, use_container_width=True)
                        opts = [\'Booked\', \'Reschedule\', \'Completed\']
                        current_index = opts.index(sheet_status) if sheet_status in opts else 0
                        selected_status = col_stat.selectbox("Status", options=opts, index=current_index, key=f"status_update_select_{idx_row}")
                        if selected_status != sheet_status:
                            update_survey_status_in_tidb(survey_id, selected_status)
                            if selected_status == \'Completed\':
                                st.success("Please upload verification photo:")
                                uploaded_survey_pic = st.file_uploader("Upload Photo", type=[\'png\',\'jpg\',\'jpeg\'], key=f"ref_upload_survey_{idx_row}")
                                if uploaded_survey_pic:
                                    photo_url = "https://drive.google.com/drive/folders/12yAeMAlI4rfX52CE6J402a5c_0nTwfpj"
                                    update_survey_status_in_tidb(survey_id, selected_status, photo_url)
                        st.divider()
            else:
                st.info("No surveys for this date.")
        display_footer()
    elif st.session_state.page == "design_select":
        display_logo(); st.title("Wakefit Selector")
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
                filt = df_material[df_material.apply(lambda x: search.lower() in str(x.get(\'material_name\', \'\')).lower() or search.lower() in str(x.get(m_crm, \'\')).lower(), axis=1)]
            else:
                filt = df_material
            mat_disp = filt.apply(lambda x: f" {x.get(\'material_name\', \'Unknown\')} ({x.get(m_crm)})", axis=1).tolist()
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
            m_crm_col = "code"; m_name_col = "name"; m_price_col = "price"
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
                    st.markdown(f"<div class=\'card material-card\'><b>{m_name}</b><br>Code: {formatted_id}<br>Price: ₹{price}</div>", unsafe_allow_html=True)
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
            st.subheader("🛒 Items in Cart")
            grand_total = 0
            for i, item in enumerate(st.session_state.cart):
                item_total = item["price"] * item["qty"]; grand_total += item_total
                formatted_id = format_sku(item[\'id\'])
                with st.container():
                    col_txt, col_edit = st.columns([3, 1])
                    col_txt.markdown(f"""
                    <div style=\'background-color: #f9f9f9; padding: 10px; border-radius: 5px; margin-bottom: 10px; border-left: 5px solid #1A237E;\'>
                        <b>{item[\'name\']}</b><br>
                        <small>SKU: {formatted_id}</small><br>
                        <span>₹{item[\'price\']} x {item[\'qty\']} = <b>₹{item_total:,.2f}</b></span>
                    </div>
                    """, unsafe_allow_html=True)
                    new_qty = col_edit.number_input("Qty", min_value=0, value=item["qty"], key=f"edit_{i}")
                    if new_qty != item["qty"]:
                        if new_qty == 0: st.session_state.cart.pop(i)
                        else: st.session_state.cart[i]["qty"] = new_qty
                        st.rerun()
            st.divider()
            dp = st.number_input("Discount %", 0.0, 100.0, value=None, placeholder="0.0", step=0.1);
            dp_val = dp if dp is not None else 0.0
            da = (grand_total * dp_val) / 100
            delivery_charge = 1000
            ft = grand_total - da + delivery_charge
            st.markdown(f"### Total (incl. ₹1000 delivery): ₹{ft:,.2f}")
            uploaded_files = st.file_uploader("Reference image", type=["png", "jpg", "jpeg"], accept_multiple_files=True)
            if uploaded_files:
                for uploaded_file in uploaded_files:
                    st.image(uploaded_file, caption=f"Uploaded: {uploaded_file.name}", use_container_width=True)
            col_clr, col_prnt = st.columns(2)
            if col_clr.button("🗑️ Clear Cart", type="primary", use_container_width=True): st.session_state.cart = []; st.rerun()
            if col_prnt.button("🖨️ Print PDF", use_container_width=True):
                pdf = FPDF(); pdf.add_page(); pdf.image(\'wakefit logo.png\', x=175, y=10, w=25)
                pdf.set_font("Arial", "B", 16); pdf.set_xy(30, 15); pdf.cell(0, 10, "Wakefit Quotation", 0, 1, "C"); pdf.ln(5)
                pdf.set_font("Arial", "", 12);
                pdf.cell(190, 10, f"Customer Name: {customer_name}", 0, 1)
                if phone_number:
                    pdf.cell(190, 10, f"Phone: {phone_number}", 0, 1)
                pdf.cell(190, 10, f"Partner: {partner_name}", 0, 1)
                pdf.cell(190, 10, f"Design: {st.session_state.selected_design_name}", 0, 1)
                curr_date = date.today().strftime(\'%d-%m-%Y\')
                pdf.cell(190, 10, f"Date: {curr_date}", 0, 1)
                pdf.multi_cell(190, 10, f"Remarks: {special_remarks}"); pdf.ln(5)
                def draw_header(p):
                    p.set_font("Arial", "B", 12)
                    p.cell(100, 10, "Product (Code)", 1); p.cell(20, 10, "Qty", 1, 0, "C"); p.cell(35, 10, "Price", 1, 0, "C"); p.cell(35, 10, "Total", 1, 1, "C")
                    p.set_font("Arial", "", 10)
                draw_header(pdf)
                for item in st.session_state.cart:
                    if pdf.get_y() > 250: pdf.add_page(); draw_header(pdf)
                    y_pre = pdf.get_y(); pdf.multi_cell(100, 10, f"{item[\'name\']} ({item[\'id\']})", 1); rh = pdf.get_y() - y_pre
                    pdf.set_xy(110, y_pre); pdf.cell(20, rh, str(item[\'qty\']), 1, 0, "C"); pdf.cell(35, rh, f"Rs.{item[\'price\']}", 1, 0, "C"); pdf.cell(35, rh, f"Rs.{item[\'price\']*item[\'qty\']}", 1, 1, "C")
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
                if uploaded_files:
                    for idx, file in enumerate(uploaded_files):
                        if pdf.get_y() > 180: pdf.add_page()
                        ext = file.name.split(\'.\')[-1]
                        tp = f"temp_design_{idx}.{ext}"
                        with open(tp, "wb") as f: f.write(file.getbuffer())
                        pdf.ln(5); pdf.cell(190, 10, f"Reference Image {idx+1}:", 0, 1); pdf.image(tp, x=10, w=100)
                pdf.set_y(-20); pdf.set_font("Arial", "", 8); pdf.cell(190, 10, "© 2026 Wakefit. All Rights Reserved", 0, 0, "C")
                local_pdf_path = "quotation.pdf"
                pdf.output(local_pdf_path)
                b64 = base64.b64encode(open(local_pdf_path, "rb").read()).decode(\'latin-1\')
                clean_cust = customer_name.replace(\' \', \'_\').strip() if customer_name else "Customer"
                clean_partner = partner_name.replace(\' \', \'_\').strip() if partner_name else "Partner"
                filename = f"{clean_cust}_{clean_partner}_{curr_date}.pdf"
                st.session_state.pdf_ready = True
                st.session_state.pdf_b64 = b64
                st.session_state.pdf_filename = filename
                st.session_state.pdf_customer_name = customer_name
                st.session_state.final_amount_val = f"{ft:,.2f}"
                st.rerun()
            if st.session_state.get("pdf_ready"):
                href = f\'<a href="data:application/octet-stream;base64,{st.session_state.pdf_b64}" download="{st.session_state.pdf_filename}"><button style="width:100%; padding:10px; background-color:#1A237E; color:white; border:none; border-radius:8px; margin-bottom:10px;">Download Quotation</button></a>\'
                st.markdown(href, unsafe_allow_html=True)
                if st.button("Share on Whatsapp", use_container_width=True):
                    if not phone_number:
                        st.error("Please enter a phone number.")
                    else:
                        with st.spinner("Sharing quotation... "):
                            try:
                                upload_url = "https://media.smsgupshup.com/GatewayAPI/rest"
                                payload = {
                                    \'method\': \'UploadMedia\',
                                    \'media_type\': \'document\',
                                    \'v\': \'1.1\',
                                    \'format\': \'json\',
                                    \'auth_scheme\': \'plain\',
                                    \'userid\': \'2000264220\',
                                    \'password\': \'IakKOS7Ot\'
                                }
                                files = [(\'media_file\', (\'quotation.pdf\', open(\'quotation.pdf\', \'rb\'), \'application/pdf\'))]
                                r1 = requests.post(upload_url, data=payload, files=files)
                                res1 = r1.json()
                                if res1.get("response", {}).get("status") == "success":
                                    media_id = res1["response"]["id"]
                                    send_url = "https://mediaapi.smsgupshup.com/GatewayAPI/rest"
                                    headers = {\'Content-Type\': \'application/x-www-form-urlencoded\'}
                                    data = {
                                        \'method\': \'sendMessage\',
                                        \'send_to\': phone_number,
                                        \'msg_type\': \'HSM\',
                                        \'isHSM\': \'true\',
                                        \'v\': \'1.1\',
                                        \'format\': \'json\',
                                        \'auth_scheme\': \'plain\',
                                        \'userid\': \'2000264220\',
                                        \'password\': \'IakKOS7Ot\',
                                        \'media_id\': media_id,
                                        \'filename\': \'Wakefit Wall Makeover Quotation.pdf\',
                                        \'whatsAppTemplateId\': \'2216484149134300\',
                                        \'var1\': st.session_state.pdf_customer_name,
                                        \'var2\': st.session_state.final_amount_val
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
            if st.button("← Back to Materials"):
                st.session_state.page = "material_listing"
                st.session_state.pdf_ready = False
                st.rerun()
        display_footer()
