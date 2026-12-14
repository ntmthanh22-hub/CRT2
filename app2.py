import streamlit as st
import pandas as pd
import datetime
import os
import sqlite3
import requests
from PIL import Image, ImageDraw, ImageFont
import io

st.set_page_config(
    page_title="CRT Hệ thống quản lí lịch trình chăm sóc sức khỏe",
    page_icon="🌿",
    layout="wide"
)

# =====================================================================
# ÉP FONT TIMES NEW ROMAN & CỠ CHỮ RÕ RÀNG TRÊN TOÀN BỘ GIAO DIỆN WEB
# =====================================================================
st.markdown("""
<style>
    html, body, [class*="css"], .stMarkdown, .stTextInput, .stNumberInput,
    .stSelectbox, .stDateInput, .stButton, .stCheckbox, .stAlert, .stCaption {
        font-family: "Times New Roman", Times, serif !important;
        font-size: 14pt !important;
    }
    h1 {
        font-family: "Times New Roman", Times, serif !important;
        font-size: 26pt !important;
        font-weight: 700 !important;
    }
    h2, .stSubheader {
        font-family: "Times New Roman", Times, serif !important;
        font-size: 20pt !important;
        font-weight: 700 !important;
    }
    h3 {
        font-family: "Times New Roman", Times, serif !important;
        font-size: 16pt !important;
        font-weight: 700 !important;
    }
    [data-testid="stMetricLabel"] {
        font-family: "Times New Roman", Times, serif !important;
        font-size: 14pt !important;
        font-weight: 600 !important;
    }
    [data-testid="stMetricValue"] {
        font-family: "Times New Roman", Times, serif !important;
        font-size: 22pt !important;
        font-weight: 700 !important;
    }
    [data-testid="stDataFrame"] * {
        font-family: "Times New Roman", Times, serif !important;
        font-size: 14pt !important;
    }
</style>
""", unsafe_allow_html=True)

# =====================================================================
# PHẦN 0: CƠ SỞ DỮ LIỆU THEO EMAIL & LƯỢT TRUY CẬP (GOOGLE SHEET + SQLITE DỰ PHÒNG)
# =====================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE_DIR, "health_schedule_by_email.db")
COUNT_COL = "Số hoạt động trong một ngày"


def get_script_url():
    try:
        return st.secrets.get("APPS_SCRIPT_URL", "").strip()
    except Exception:
        return ""


def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            name TEXT NOT NULL,
            cycle INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            mode_tag TEXT DEFAULT 'Gộp việc'
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_settings (
            email TEXT PRIMARY KEY,
            global_start_date TEXT NOT NULL,
            total_days INTEGER DEFAULT 30
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS checkin_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            target_date TEXT NOT NULL,
            activity_name TEXT NOT NULL,
            completed INTEGER DEFAULT 0,
            updated_at TEXT NOT NULL,
            UNIQUE(email, target_date, activity_name)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS page_visits (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            visit_count INTEGER NOT NULL DEFAULT 0
        )
    ''')

    cursor.execute('''
        INSERT OR IGNORE INTO page_visits (id, visit_count) VALUES (1, 0)
    ''')

    conn.commit()
    conn.close()


def cong_mot_luot_truy_cap():
    url = get_script_url()
    if url:
        try:
            resp = requests.get(url, params={"action": "inc_visit"}, timeout=10)
            if resp.ok:
                return int(resp.json().get("visit_count", 0))
        except Exception:
            pass

    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('UPDATE page_visits SET visit_count = visit_count + 1 WHERE id = 1')
    cursor.execute('SELECT visit_count FROM page_visits WHERE id = 1')
    row = cursor.fetchone()
    conn.commit()
    conn.close()
    return int(row[0]) if row else 0


def lay_so_luot_truy_cap():
    url = get_script_url()
    if url:
        try:
            resp = requests.get(url, params={"action": "get_visit"}, timeout=10)
            if resp.ok:
                return int(resp.json().get("visit_count", 0))
        except Exception:
            pass

    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('SELECT visit_count FROM page_visits WHERE id = 1')
    row = cursor.fetchone()
    conn.close()
    return int(row[0]) if row else 0


def chuan_hoa_email(raw_email):
    return (raw_email or "").strip().lower()


def ensure_default_user_data(email):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    today_str = datetime.date.today().strftime("%Y-%m-%d")

    cursor.execute('SELECT global_start_date, total_days FROM user_settings WHERE email = ?', (email,))
    setting_row = cursor.fetchone()
    if not setting_row:
        cursor.execute(
            'INSERT INTO user_settings (email, global_start_date, total_days) VALUES (?, ?, ?)',
            (email, today_str, 30)
        )

    cursor.execute('SELECT COUNT(*) FROM user_activities WHERE email = ?', (email,))
    if cursor.fetchone()[0] == 0:
        default_acts = [
            (email, "Tưới cây ban công", 2, today_str, "Gộp việc"),
            (email, "Tập yoga buổi sáng", 3, today_str, "Gộp việc"),
            (email, "Uống vitamin / chăm sóc sức khỏe", 5, today_str, "Giãn cách")
        ]
        cursor.executemany(
            'INSERT INTO user_activities (email, name, cycle, start_date, mode_tag) VALUES (?, ?, ?, ?, ?)',
            default_acts
        )

    conn.commit()
    conn.close()


def load_user_settings(email):
    ensure_default_user_data(email)
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('SELECT global_start_date, total_days FROM user_settings WHERE email = ?', (email,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return datetime.datetime.strptime(row[0], "%Y-%m-%d").date(), int(row[1])
    return datetime.date.today(), 30


def save_user_settings(email, global_start_date, total_days):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO user_settings (email, global_start_date, total_days)
        VALUES (?, ?, ?)
        ON CONFLICT(email) DO UPDATE SET
            global_start_date = excluded.global_start_date,
            total_days = excluded.total_days
    ''', (email, global_start_date.strftime("%Y-%m-%d"), int(total_days)))
    conn.commit()
    conn.close()


def load_activities_db(email):
    ensure_default_user_data(email)
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('SELECT name, cycle, start_date, mode_tag FROM user_activities WHERE email = ? ORDER BY id ASC', (email,))
    rows = cursor.fetchall()
    conn.close()

    activities = []
    for r in rows:
        activities.append({
            "name": r[0],
            "cycle": int(r[1]),
            "start_date": datetime.datetime.strptime(r[2], "%Y-%m-%d").date(),
            "mode_tag": r[3] if r[3] else "Gộp việc"
        })
    return activities


def save_activities_db(email, activities):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM user_activities WHERE email = ?', (email,))
    for act in activities:
        cursor.execute(
            'INSERT INTO user_activities (email, name, cycle, start_date, mode_tag) VALUES (?, ?, ?, ?, ?)',
            (email, act["name"], int(act["cycle"]), act["start_date"].strftime("%Y-%m-%d"), act.get("mode_tag", "Gộp việc"))
        )
    conn.commit()
    conn.close()


def load_checkins_db(email):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT target_date, activity_name, completed FROM checkin_logs WHERE email = ?',
        (email,)
    )
    rows = cursor.fetchall()
    conn.close()

    logs = {}
    for target_date, act_name, completed in rows:
        logs[(target_date, act_name)] = bool(completed)
    return logs


def save_checkin_status(email, target_date_str, activity_name, completed):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute('''
        INSERT INTO checkin_logs (email, target_date, activity_name, completed, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(email, target_date, activity_name) DO UPDATE SET
            completed = excluded.completed,
            updated_at = excluded.updated_at
    ''', (email, target_date_str, activity_name, 1 if completed else 0, now_str))
    conn.commit()
    conn.close()


# =====================================================================
# PHẦN 1: LÕI THUẬT TOÁN TOÁN HỌC (CRT CHUẨN & EUCLID MỞ RỘNG)
# =====================================================================

def thuc_hien_euclid_mo_rong(a, b):
    if a == 0:
        return b, 0, 1
    gcd, x1, y1 = thuc_hien_euclid_mo_rong(b % a, a)
    x = y1 - (b // a) * x1
    y = x1
    return gcd, x, y


def dinh_ly_phan_du_trung_hoa(a, m):
    M = 1
    for m_i in m:
        M *= m_i

    x = 0
    for a_i, m_i in zip(a, m):
        M_i = M // m_i
        gcd, e_i, _ = thuc_hien_euclid_mo_rong(M_i, m_i)

        if gcd != 1:
            raise ValueError(f"Các chu kỳ không nguyên tố cùng nhau tại m_i = {m_i}")

        x += a_i * M_i * e_i

    return x % M, M


def tao_loi_khuyen_ai(day_date_str, due_acts, completed_acts, all_activities):
    mode_map = {act["name"]: act.get("mode_tag", "Gộp việc") for act in all_activities}
    missing = [act_name for act_name in due_acts if act_name not in completed_acts]
    done = [act_name for act_name in due_acts if act_name in completed_acts]

    if not due_acts:
        return "Không có hoạt động đến hạn; hãy dùng thời gian này nghỉ ngơi hoặc chuẩn bị trước cho ngày trùng lịch kế tiếp."

    if not missing:
        return f"Bạn đã hoàn thành đủ {len(done)}/{len(due_acts)} mục trong ngày {day_date_str}. Hãy duy trì nhịp độ này."

    gop_viec = [name for name in missing if mode_map.get(name) == "Gộp việc"]
    gian_cach = [name for name in missing if mode_map.get(name) == "Giãn cách"]

    tips = [f"Còn thiếu {len(missing)}/{len(due_acts)} mục: {', '.join(missing)}."]
    if gop_viec and gian_cach:
        tips.append(
            f"Nên gộp nhanh nhóm ({', '.join(gop_viec)}) vào một khung giờ cố định, và tách riêng nhóm ({', '.join(gian_cach)}) sang khung giờ khác trong ngày {day_date_str} để thực hiện đầy đủ."
        )
    elif gop_viec:
        tips.append(
            f"Các mục này thuộc nhóm Gộp việc, hãy sắp xếp làm nối tiếp trong cùng một khung giờ trên {day_date_str} để tiết kiệm thời gian."
        )
    else:
        tips.append(
            f"Các mục này thuộc nhóm Giãn cách, hãy chia thành các khung giờ cách nhau hợp lý trong ngày {day_date_str} để thực hiện đầy đủ."
        )
    return " ".join(tips)


# =====================================================================
# PHẦN 2: ĐĂNG NHẬP BẰNG EMAIL & QUẢN LÝ SIDEBAR
# =====================================================================

st.title("🌿 Hệ thống quản lí lịch trình chăm sóc sức khỏe")

if "da_cong_luot_truy_cap" not in st.session_state:
    cong_mot_luot_truy_cap()
    st.session_state.da_cong_luot_truy_cap = True

query_email = chuan_hoa_email(st.query_params.get("email", ""))
if "user_email" not in st.session_state:
    st.session_state.user_email = query_email

with st.container(border=True):
    col_mail1, col_mail2 = st.columns([3, 1])
    with col_mail1:
        email_input = st.text_input(
            "📧 Nhập Email của bạn để mở lại lịch trình và dấu tích đã thực hiện",
            value=st.session_state.user_email,
            placeholder="ví dụ: nguoi.dung@gmail.com"
        )
    with col_mail2:
        st.write("")
        btn_load = st.button("🔓 Mở lịch trình của tôi", use_container_width=True)

cleaned_email = chuan_hoa_email(email_input)

if not cleaned_email:
    st.info("👆 Hãy nhập **Email** của bạn rồi bấm **Mở lịch trình của tôi**. Mỗi lần quay lại chỉ cần gõ đúng Email đó là xem lại được toàn bộ lịch trình và các mục đã tích.")
    st.stop()

if btn_load or cleaned_email != st.session_state.user_email or "activities" not in st.session_state:
    st.session_state.user_email = cleaned_email
    if st.query_params.get("email", "") != cleaned_email:
        st.query_params["email"] = cleaned_email
    saved_start, saved_days = load_user_settings(cleaned_email)
    st.session_state.global_start_date = saved_start
    st.session_state.total_days = saved_days
    st.session_state.activities = load_activities_db(cleaned_email)

active_email = st.session_state.user_email
st.success(f"Đang làm việc với tài khoản: **{active_email}** — Link mở nhanh của bạn: `?email={active_email}`")

with st.sidebar:
    st.header("⚙️ Thiết lập lịch trình & Hoạt động")
    st.caption(f"Tài khoản: `{active_email}`")

    global_start_date = st.date_input(
        "📅 Ngày bắt đầu mô phỏng chung",
        value=st.session_state.get("global_start_date", datetime.date.today())
    )

    st.markdown("---")
    st.markdown("Quản lý danh sách hoạt động (uống thuốc, tưới cây, tập yoga...):")

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("➕ Thêm"):
            st.session_state.activities.append({
                "name": "Hoạt động mới",
                "cycle": 7,
                "start_date": datetime.date.today(),
                "mode_tag": "Gộp việc"
            })
            save_activities_db(active_email, st.session_state.activities)
            st.rerun()
    with col_btn2:
        if len(st.session_state.activities) > 1 and st.button("🗑️ Xóa"):
            st.session_state.activities.pop()
            save_activities_db(active_email, st.session_state.activities)
            st.rerun()

    st.markdown("---")

    updated_activities = []
    for i, act in enumerate(st.session_state.activities):
        st.markdown(f"**Hoạt động {i+1}**")
        name = st.text_input("Tên hoạt động", value=act["name"], key=f"name_act_{active_email}_{i}")
        cycle = st.number_input("Chu kỳ (ngày)", min_value=1, max_value=60, value=int(act["cycle"]), key=f"cycle_act_{active_email}_{i}")
        start_d = st.date_input("Ngày bắt đầu riêng", value=act["start_date"], key=f"date_act_{active_email}_{i}")
        mode_tag = st.selectbox(
            "Khi trùng ngày nên:",
            options=["Gộp việc", "Giãn cách"],
            index=0 if act.get("mode_tag", "Gộp việc") == "Gộp việc" else 1,
            key=f"mode_act_{active_email}_{i}"
        )

        updated_activities.append({
            "name": name,
            "cycle": cycle,
            "start_date": start_d,
            "mode_tag": mode_tag
        })
        st.markdown("---")

    total_days = st.slider(
        "Số ngày mô phỏng lịch trình",
        min_value=10,
        max_value=120,
        value=int(st.session_state.get("total_days", 30))
    )

    if updated_activities != st.session_state.activities:
        st.session_state.activities = updated_activities
        save_activities_db(active_email, st.session_state.activities)

    if (
        global_start_date != st.session_state.get("global_start_date")
        or total_days != st.session_state.get("total_days")
    ):
        st.session_state.global_start_date = global_start_date
        st.session_state.total_days = total_days
        save_user_settings(active_email, global_start_date, total_days)


# =====================================================================
# PHẦN 3: TÍNH TOÁN LỊCH TRÌNH CRT & DỮ LIỆU ĐÃ THỰC HIỆN
# =====================================================================
m = [act["cycle"] for act in st.session_state.activities]
names = [act["name"] for act in st.session_state.activities]
start_dates = [act["start_date"] for act in st.session_state.activities]
a = [(act_start - global_start_date).days for act_start in start_dates]

try:
    first_collision, system_period = dinh_ly_phan_du_trung_hoa(a, m)
    math_error = None
except ValueError as err:
    math_error = str(err)
    system_period = 1
    for val in m:
        system_period *= val

checkin_logs = load_checkins_db(active_email)

schedule_data = []
due_items_by_date = []
reminder_rows = []

for i in range(total_days):
    current_day_index = i + 1
    actual_date = global_start_date + datetime.timedelta(days=i)
    iso_date_str = actual_date.strftime("%Y-%m-%d")
    date_str = actual_date.strftime("%d/%m/%Y")

    row = {
        "Ngày thứ": current_day_index,
        "Ngày cụ thể": date_str
    }

    active_count = 0
    done_count = 0
    due_names_today = []
    done_names_today = []

    for act in st.session_state.activities:
        name = act["name"]
        cycle = act["cycle"]
        act_start = act["start_date"]
        mode_tag = act.get("mode_tag", "Gộp việc")

        if cycle <= 0:
            cycle = 1

        if actual_date >= act_start:
            delta_days = (actual_date - act_start).days
            is_due = (delta_days % cycle == 0)
        else:
            is_due = False

        if is_due:
            active_count += 1
            due_names_today.append(name)
            is_done = checkin_logs.get((iso_date_str, name), False)
            if is_done:
                done_count += 1
                done_names_today.append(name)

            row[name] = "✅ Đã xong" if is_done else "⏳ Chưa làm"

            due_items_by_date.append({
                "iso_date": iso_date_str,
                "date_label": date_str,
                "day_index": current_day_index,
                "activity_name": name,
                "mode_tag": mode_tag,
                "completed": is_done
            })
        else:
            row[name] = ""

    row[COUNT_COL] = active_count
    row["Đã hoàn thành"] = f"{done_count}/{active_count}" if active_count > 0 else ""
    schedule_data.append(row)

    if active_count >= 2:
        missing_today = [n for n in due_names_today if n not in done_names_today]
        loai_trung = "TRÙNG TOÀN BỘ" if active_count == len(names) else f"TRÙNG {active_count}/{len(names)} MỤC"
        reminder_rows.append({
            "Mức độ trùng": loai_trung,
            "Ngày thứ": current_day_index,
            "Ngày cụ thể": date_str,
            "Còn thiếu / Chưa làm": ", ".join(missing_today) if missing_today else "Không thiếu (Đã đủ)",
            "Tiến độ": f"{done_count}/{active_count}",
            "_due_names": due_names_today,
            "_done_names": done_names_today
        })

df = pd.DataFrame(schedule_data)
df_reminders = pd.DataFrame(
    [{k: v for k, v in r.items() if not k.startswith("_")} for r in reminder_rows]
)

if math_error:
    st.error(f"⚠️ Lỗi toán học Định lý Phần dư Trung Hoa: {math_error}. Hệ thống yêu cầu các chu kỳ phải đôi một nguyên tố cùng nhau (GCD = 1).")

total_due_tasks = len(due_items_by_date)
total_done_tasks = sum(1 for item in due_items_by_date if item["completed"])

col1, col2, col3, col4 = st.columns(4)
col1.metric("Chu kỳ lặp lại tổng thể (M)", f"{system_period} ngày")
col2.metric("Số hoạt động quản lý", f"{len(names)} hoạt động")
col3.metric("Ngày cao điểm nhất", f"{df[COUNT_COL].max()} việc/ngày")
col4.metric("Tiến độ đã tích hoàn thành", f"{total_done_tasks}/{total_due_tasks} mục")


# =====================================================================
# PHẦN 4: BẢNG LỜI NHẮC TRÙNG LỊCH (CRT) & LỜI KHUYÊN AI
# =====================================================================
st.markdown("---")
st.subheader("🔔 Bảng Lời Nhắc Trùng Lịch (Định lý Phần dư Trung Hoa)")

if not df_reminders.empty:
    all_collision_count = sum(1 for r in reminder_rows if r["Mức độ trùng"] == "TRÙNG TOÀN BỘ")
    st.success(
        f"Đã phát hiện **{len(reminder_rows)} ngày có trùng lịch** "
        f"(trong đó có **{all_collision_count} ngày trùng toàn bộ {len(names)} hoạt động**)."
    )

    def highlight_reminder(s):
        if s.get("Mức độ trùng") == "TRÙNG TOÀN BỘ":
            return ['background-color: #ffd6d6; font-weight: bold;'] * len(s)
        return ['background-color: #fff4d6;'] * len(s)

    st.dataframe(df_reminders.style.apply(highlight_reminder, axis=1), use_container_width=True)

    with st.expander("🤖 Xem chi tiết Lời khuyên AI & Nhắc nhở sắp xếp thời gian từng ngày trùng lịch", expanded=True):
        for r in reminder_rows:
            badge = "🔴 TRÙNG TOÀN BỘ" if r["Mức độ trùng"] == "TRÙNG TOÀN BỘ" else f"🟡 {r['Mức độ trùng']}"
            loi_khuyen = tao_loi_khuyen_ai(
                r["Ngày cụ thể"],
                r["_due_names"],
                r["_done_names"],
                st.session_state.activities
            )
            st.markdown(
                f"**{badge} — Ngày thứ {r['Ngày thứ']} ({r['Ngày cụ thể']})** | Tiến độ: **{r['Tiến độ']}**  \n"
                f"• *Nhắc nhở mục còn thiếu:* {r['Còn thiếu / Chưa làm']}  \n"
                f"• *Lời khuyên AI:* {loi_khuyen}"
            )
            st.markdown("---")
else:
    st.info("💡 Trong khoảng ngày mô phỏng hiện tại chưa có ngày nào trùng từ 2 hoạt động trở lên. Bạn có thể tăng số ngày mô phỏng hoặc điều chỉnh chu kỳ để quan sát các mốc trùng lịch CRT.")


# =====================================================================
# PHẦN 5: TÍCH CHỌN HOẠT ĐỘNG ĐÃ THỰC HIỆN THEO NGÀY
# =====================================================================
st.markdown("---")
st.subheader("✔️ Tích Chọn Hoạt Động Đã Thực Hiện")
st.caption("Chọn ngày có hoạt động đến hạn để tích vào ô đã làm hoặc chưa làm. Mọi thay đổi được lưu tự động theo Email của bạn.")

available_dates = []
seen_dates = set()
for item in due_items_by_date:
    key_d = (item["iso_date"], item["date_label"], item["day_index"])
    if key_d not in seen_dates:
        seen_dates.add(key_d)
        available_dates.append(key_d)

if available_dates:
    today_iso = datetime.date.today().strftime("%Y-%m-%d")
    default_idx = 0
    for idx, d_item in enumerate(available_dates):
        if d_item[0] == today_iso:
            default_idx = idx
            break

    selected_date_tuple = st.selectbox(
        "Chọn ngày cần tích hoạt động:",
        options=available_dates,
        index=default_idx,
        format_func=lambda x: f"Ngày thứ {x[2]} ({x[1]})"
    )

    sel_iso, sel_label, sel_day_idx = selected_date_tuple
    day_items = [item for item in due_items_by_date if item["iso_date"] == sel_iso]

    with st.container(border=True):
        for idx_item, item in enumerate(day_items):
            act_name = item["activity_name"]
            checked_val = st.checkbox(
                f"Đã thực hiện: **{act_name}** ({item['mode_tag']})",
                value=item["completed"],
                key=f"chk_{active_email}_{sel_iso}_{act_name}_{idx_item}"
            )
            if checked_val != item["completed"]:
                save_checkin_status(active_email, sel_iso, act_name, checked_val)
                st.rerun()
else:
    st.info("Chưa có hoạt động nào đến hạn trong khoảng ngày mô phỏng.")


# =====================================================================
# PHẦN 6: BẢNG LỊCH TRÌNH CHI TIẾT & PHÂN TẢI TRỌNG
# =====================================================================
st.markdown("---")
st.subheader("📅 Bảng Lịch Trình Chi Tiết & Phân Tải Trọng")

def highlight_busy(s):
    if s[COUNT_COL] >= 2:
        return ['background-color: #ffe6e6'] * len(s)
    return [''] * len(s)

st.dataframe(df.style.apply(highlight_busy, axis=1), use_container_width=True)


# =====================================================================
# PHẦN 7: TÍNH NĂNG TẢI XUỐNG ẢNH TỰ ĐỘNG (CHỮ TO + ĐỂ TRỐNG KHI KHÔNG CÓ LỊCH)
# =====================================================================
st.markdown("---")
st.subheader("📥 Xuất Hình Ảnh Bảng Lịch Trình")


def load_vietnamese_fonts():
    font_candidates = [
        ("Times New Roman.ttf", "Times New Roman Bold.ttf"),
        ("times.ttf", "timesbd.ttf"),
        ("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf"),
        ("DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf"),
        ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
    ]
    for reg_f, bold_f in font_candidates:
        if os.path.exists(reg_f):
            b_path = bold_f if os.path.exists(bold_f) else reg_f
            return (
                ImageFont.truetype(reg_f, 24),
                ImageFont.truetype(b_path, 24),
                ImageFont.truetype(b_path, 30),
                ImageFont.truetype(reg_f, 21),
            )

    try:
        if os.name == "nt":
            return (
                ImageFont.truetype("times.ttf", 24),
                ImageFont.truetype("timesbd.ttf", 24),
                ImageFont.truetype("timesbd.ttf", 30),
                ImageFont.truetype("times.ttf", 21),
            )
        return (
            ImageFont.truetype("DejaVuSans.ttf", 24),
            ImageFont.truetype("DejaVuSans-Bold.ttf", 24),
            ImageFont.truetype("DejaVuSans-Bold.ttf", 30),
            ImageFont.truetype("DejaVuSans.ttf", 21),
        )
    except Exception:
        default_f = ImageFont.load_default()
        return default_f, default_f, default_f, default_f


def tao_anh_tu_dataframe_phan(dataframe, tieu_de_phan):
    df_export = dataframe.copy()
    for col in df_export.columns:
        if col not in ["Ngày thứ", "Ngày cụ thể", COUNT_COL, "Đã hoàn thành"]:
            def map_symbol(val_str):
                s = str(val_str).strip()
                if "✅ Đã xong" in s:
                    return "[XONG]"
                if "⏳ Chưa làm" in s:
                    return "[CHUA LAM]"
                return ""
            df_export[col] = df_export[col].apply(map_symbol)

    row_height = 56
    header_height = 102
    img_width = 1650
    img_height = header_height + (len(df_export) + 1) * row_height + 40

    image = Image.new("RGB", (img_width, img_height), color=(255, 255, 255))
    draw = ImageDraw.Draw(image)

    font, font_bold, font_title, font_note = load_vietnamese_fonts()

    draw.text((25, 16), f"BẢNG LỊCH TRÌNH CHĂM SÓC SỨC KHỎE - {tieu_de_phan}", fill=(24, 119, 242), font=font_title)
    draw.text(
        (25, 58),
        "Chú thích:   [XONG] = Đã thực hiện   |   [CHUA LAM] = Chưa thực hiện   |   Ô trống = Không có lịch",
        fill=(40, 40, 40),
        font=font_note
    )

    columns = list(df_export.columns)
    x_start = 25
    y_start = header_height
    col_width = (img_width - 50) / len(columns)

    for col_idx, col_name in enumerate(columns):
        draw.rectangle(
            [x_start + col_idx * col_width, y_start, x_start + (col_idx + 1) * col_width, y_start + row_height],
            fill=(232, 238, 248),
            outline=(175, 175, 175)
        )
        draw.text((x_start + col_idx * col_width + 12, y_start + 14), str(col_name), fill=(0, 0, 0), font=font_bold)

    curr_y = y_start + row_height
    for _, row in df_export.iterrows():
        is_busy_row = row.get(COUNT_COL, 0) >= 2
        for col_idx, col_name in enumerate(columns):
            val = str(row[col_name])
            cell_bg = (255, 236, 236) if is_busy_row else (255, 255, 255)
            text_color = (45, 45, 45)
            use_bold = False

            if col_name not in ["Ngày thứ", "Ngày cụ thể", COUNT_COL, "Đã hoàn thành"]:
                if val == "[XONG]":
                    cell_bg = (224, 247, 230)
                    text_color = (15, 118, 45)
                    use_bold = True
                elif val == "[CHUA LAM]":
                    cell_bg = (255, 247, 214)
                    text_color = (165, 85, 0)
                    use_bold = True

            draw.rectangle(
                [x_start + col_idx * col_width, curr_y, x_start + (col_idx + 1) * col_width, curr_y + row_height],
                fill=cell_bg,
                outline=(205, 205, 205)
            )
            draw.text(
                (x_start + col_idx * col_width + 12, curr_y + 14),
                val,
                fill=text_color,
                font=font_bold if use_bold else font
            )
        curr_y += row_height

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    buf.seek(0)
    return buf


show_preview_mobile = st.toggle("📱 Bật chế độ xem trước ảnh trực tiếp trên điện thoại", value=False)

if total_days <= 30:
    st.markdown("Lịch trình ngắn (<= 30 ngày), hệ thống xuất thành **1 ảnh duy nhất** với cỡ chữ lớn, rõ ràng:")
    img_bytes = tao_anh_tu_dataframe_phan(df, "TOÀN BỘ LỊCH TRÌNH")
    st.download_button(
        label="🖼️ Tải xuống Bảng Lịch Trình (.png)",
        data=img_bytes,
        file_name="bang_lich_trinh_chi_tiet.png",
        mime="application/octet-stream",
        help="Tải ảnh toàn bộ lịch trình với cỡ chữ lớn, dễ nhìn."
    )
    if show_preview_mobile:
        st.image(img_bytes, caption="TOÀN BỘ LỊCH TRÌNH", use_container_width=True)
else:
    st.markdown(f"Lịch trình dài ({total_days} ngày > 30 ngày), hệ thống đã tự động chia thành **2 phần riêng biệt**:")

    mid_index = len(df) // 2
    df_part1 = df.iloc[:mid_index]
    df_part2 = df.iloc[mid_index:]

    col_img1, col_img2 = st.columns(2)

    with col_img1:
        img_bytes_1 = tao_anh_tu_dataframe_phan(df_part1, "PHẦN 1 (Nửa đầu)")
        st.download_button(
            label="🖼️ Tải ảnh Phần 1 (Nửa đầu)",
            data=img_bytes_1,
            file_name="lich_trinh_phan_1.png",
            mime="application/octet-stream",
            help="Tải ảnh nửa đầu lịch trình."
        )
        if show_preview_mobile:
            st.image(img_bytes_1, caption="PHẦN 1 (Nửa đầu)", use_container_width=True)

    with col_img2:
        img_bytes_2 = tao_anh_tu_dataframe_phan(df_part2, "PHẦN 2 (Nửa sau)")
        st.download_button(
            label="🖼️ Tải ảnh Phần 2 (Nửa sau)",
            data=img_bytes_2,
            file_name="lich_trinh_phan_2.png",
            mime="application/octet-stream",
            help="Tải ảnh nửa sau lịch trình."
        )
        if show_preview_mobile:
            st.image(img_bytes_2, caption="PHẦN 2 (Nửa sau)", use_container_width=True)


# =====================================================================
# PHẦN 8: SỐ LƯỢT TRUY CẬP Ở CUỐI GIAO DIỆN XEM LỊCH
# =====================================================================
st.markdown("---")
st.caption(f"Số lượt truy cập: {lay_so_luot_truy_cap()}")
