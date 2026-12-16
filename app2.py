import streamlit as st
import pandas as pd
import datetime
import os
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
# PHẦN 0: CƠ SỞ DỮ LIỆU VĨNH VIỄN TRÊN GOOGLE SHEETS (QUA APPS SCRIPT)
# =====================================================================
COUNT_COL = "Số hoạt động trong một ngày"


def get_script_url():
    try:
        return st.secrets.get("APPS_SCRIPT_URL", "").strip()
    except Exception:
        return ""


def call_apps_script_get(params):
    url = get_script_url()
    if not url:
        return None
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    return resp.json()


def call_apps_script_post(payload):
    url = get_script_url()
    if not url:
        return None
    resp = requests.post(url, json=payload, timeout=15)
    resp.raise_for_status()
    return resp.json()


def parse_date_safe(val, fallback):
    if not val:
        return fallback
    s = str(val).strip()
    if "T" in s:
        s = s.split("T")[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return fallback


def cong_mot_luot_truy_cap():
    try:
        res = call_apps_script_get({"action": "inc_visit"})
        if res and res.get("status") == "ok":
            count = int(res.get("visit_count", 0))
            st.session_state["cached_visit_count"] = count
            st.session_state["cloud_sync_ok"] = True
            return count
    except Exception as e:
        st.session_state["cloud_sync_ok"] = False
        st.session_state["cloud_sync_error"] = str(e)
    return st.session_state.get("cached_visit_count", 0)


def lay_so_luot_truy_cap():
    if "cached_visit_count" in st.session_state:
        return st.session_state["cached_visit_count"]
    try:
        res = call_apps_script_get({"action": "get_visit"})
        if res and res.get("status") == "ok":
            count = int(res.get("visit_count", 0))
            st.session_state["cached_visit_count"] = count
            return count
    except Exception:
        pass
    return 0


def chuan_hoa_email(raw_email):
    return (raw_email or "").strip().lower()


def load_all_user_data_cloud(email):
    """
    Chỉ tải dữ liệu có thật của email từ Google Sheets.
    Nếu email chưa từng tạo lịch trình -> trả về danh sách rỗng [] (không tự sinh lịch mẫu).
    """
    today_date = datetime.date.today()

    try:
        res = call_apps_script_get({"action": "get_user_data", "email": email})
        if res and res.get("status") == "ok":
            st.session_state["cloud_sync_ok"] = True
            settings = res.get("settings")
            raw_acts = res.get("activities", [])
            raw_checkins = res.get("checkins", [])

            acts = []
            for a in raw_acts:
                if str(a.get("name", "")).strip():
                    act_start_d = parse_date_safe(a.get("start_date"), today_date)
                    acts.append({
                        "name": str(a["name"]).strip(),
                        "cycle": int(a["cycle"]),
                        "start_date": act_start_d,
                        "mode_tag": a.get("mode_tag", "Gộp việc")
                    })

            if settings and settings.get("global_start_date"):
                start_d = parse_date_safe(settings["global_start_date"], today_date)
                t_days = int(settings.get("total_days", 30))
            elif acts:
                start_d = min(act["start_date"] for act in acts)
                t_days = int(settings.get("total_days", 30)) if settings else 30
            else:
                start_d, t_days = today_date, 30

            logs = {}
            for c in raw_checkins:
                c_date = parse_date_safe(c.get("target_date"), None)
                if c_date:
                    logs[(c_date.strftime("%Y-%m-%d"), str(c["activity_name"]))] = bool(c["completed"])

            has_existing_schedule = len(acts) > 0
            return start_d, t_days, acts, logs, has_existing_schedule
    except Exception as e:
        st.session_state["cloud_sync_ok"] = False
        st.session_state["cloud_sync_error"] = str(e)

    return today_date, 30, [], {}, False


def save_user_settings(email, global_start_date, total_days):
    try:
        call_apps_script_post({
            "action": "save_settings",
            "email": email,
            "global_start_date": global_start_date.strftime("%Y-%m-%d"),
            "total_days": int(total_days)
        })
    except Exception:
        pass


def save_activities_db(email, activities):
    serialized = [
        {
            "name": act["name"],
            "cycle": int(act["cycle"]),
            "start_date": act["start_date"].strftime("%Y-%m-%d"),
            "mode_tag": act.get("mode_tag", "Gộp việc")
        }
        for act in activities
    ]
    try:
        call_apps_script_post({
            "action": "save_activities",
            "email": email,
            "activities": serialized
        })
    except Exception:
        pass


def save_checkin_status(email, target_date_str, activity_name, completed):
    try:
        call_apps_script_post({
            "action": "save_checkin",
            "email": email,
            "target_date": target_date_str,
            "activity_name": activity_name,
            "completed": bool(completed)
        })
    except Exception:
        pass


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
# PHẦN 2: MÀN HÌNH ĐĂNG NHẬP EMAIL RIÊNG TƯ
# =====================================================================

st.title("🌿 Hệ thống quản lí lịch trình chăm sóc sức khỏe")

if "da_cong_luot_truy_cap" not in st.session_state:
    cong_mot_luot_truy_cap()
    st.session_state.da_cong_luot_truy_cap = True

if "da_xac_nhan_email" not in st.session_state:
    st.session_state.da_xac_nhan_email = False
if "user_email" not in st.session_state:
    st.session_state.user_email = ""
if "has_schedule" not in st.session_state:
    st.session_state.has_schedule = False

with st.container(border=True):
    col_mail1, col_mail2 = st.columns([3, 1])
    with col_mail1:
        email_input = st.text_input(
            "📧 Nhập Email của bạn để xem lịch trình riêng tư",
            value="",
            placeholder="ví dụ: nguoi.dung@gmail.com",
            autocomplete="off"
        )
    with col_mail2:
        st.write("")
        btn_load = st.button("🔓 Mở lịch trình của tôi", use_container_width=True)

if btn_load:
    cleaned_email = chuan_hoa_email(email_input)
    if not cleaned_email or "@" not in cleaned_email or "." not in cleaned_email:
        st.warning("⚠️ Vui lòng nhập địa chỉ Email hợp lệ trước khi mở lịch trình.")
        st.stop()

    if st.query_params:
        st.query_params.clear()

    with st.spinner("Đang kiểm tra dữ liệu của tài khoản..."):
        saved_start, saved_days, saved_acts, saved_logs, has_existing = load_all_user_data_cloud(cleaned_email)

    st.session_state.user_email = cleaned_email
    st.session_state.global_start_date = saved_start
    st.session_state.total_days = saved_days
    st.session_state.activities = saved_acts
    st.session_state.checkin_logs = saved_logs
    st.session_state.has_schedule = has_existing
    st.session_state.da_xac_nhan_email = True
    st.rerun()

if not st.session_state.da_xac_nhan_email or not st.session_state.user_email:
    st.info("🔒 Vì lý do bảo mật, hệ thống chỉ hiển thị lịch trình sau khi bạn nhập **Email** và bấm **Mở lịch trình của tôi**.")
    st.markdown("---")
    st.caption(f"Số lượt truy cập: {lay_so_luot_truy_cap()}")
    st.stop()

active_email = st.session_state.user_email

col_info, col_logout = st.columns([4, 1])
with col_info:
    st.success(f"Tài khoản đang mở: **{active_email}**")
with col_logout:
    if st.button("🔒 Khóa / Đổi Email", use_container_width=True):
        for k in ["da_xac_nhan_email", "user_email", "global_start_date", "total_days", "activities", "checkin_logs", "has_schedule"]:
            st.session_state.pop(k, None)
        if st.query_params:
            st.query_params.clear()
        st.rerun()

if not st.session_state.has_schedule or len(st.session_state.activities) == 0:
    st.info(
        f"📭 Tài khoản **{active_email}** chưa có lịch trình nào được lưu trước đó. "
        "Hệ thống không chiếu sẵn lịch mẫu để giữ không gian trống cho lịch trình riêng của bạn."
    )
    with st.container(border=True):
        st.subheader("✨ Tạo lịch trình đầu tiên của bạn")
        new_start_date = st.date_input(
            "📅 Ngày bắt đầu mô phỏng chung",
            value=datetime.date.today(),
            key="init_global_start"
        )
        new_total_days = st.slider(
            "Số ngày mô phỏng lịch trình",
            min_value=10,
            max_value=120,
            value=30,
            key="init_total_days"
        )
        col_n1, col_n2 = st.columns(2)
        with col_n1:
            act_name_1 = st.text_input("Tên hoạt động thứ nhất", placeholder="Ví dụ: Uống thuốc / Tập thể dục...", key="init_act_name")
        with col_n2:
            act_cycle_1 = st.number_input("Chu kỳ lặp lại (ngày)", min_value=1, max_value=60, value=2, key="init_act_cycle")

        if st.button("💾 Lưu và bắt đầu lập lịch trình", type="primary"):
            clean_act_name = (act_name_1 or "").strip() or "Hoạt động 1"
            first_acts = [{
                "name": clean_act_name,
                "cycle": int(act_cycle_1),
                "start_date": new_start_date,
                "mode_tag": "Gộp việc"
            }]
            st.session_state.global_start_date = new_start_date
            st.session_state.total_days = int(new_total_days)
            st.session_state.activities = first_acts
            st.session_state.checkin_logs = {}
            st.session_state.has_schedule = True

            save_user_settings(active_email, new_start_date, int(new_total_days))
            save_activities_db(active_email, first_acts)
            st.rerun()

    st.markdown("---")
    st.caption(f"Số lượt truy cập: {lay_so_luot_truy_cap()}")
    st.stop()


# =====================================================================
# SIDEBAR QUẢN LÝ LỊCH TRÌNH (CHỈ KHI ĐÃ CÓ LỊCH TRÌNH)
# =====================================================================
with st.sidebar:
    st.header("⚙️ Thiết lập lịch trình & Hoạt động")
    st.caption(f"Tài khoản: `{active_email}`")

    # Tự động bao phủ cả các ngày bắt đầu sớm hơn của hoạt động (ví dụ 10/11)
    earliest_act_date = min(act["start_date"] for act in st.session_state.activities)
    default_start = min(st.session_state.get("global_start_date", earliest_act_date), earliest_act_date)

    global_start_date = st.date_input(
        "📅 Ngày bắt đầu mô phỏng chung",
        value=default_start
    )

    st.markdown("---")
    st.markdown("Quản lý danh sách hoạt động (uống thuốc, tưới cây, tập yoga...):")

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("➕ Thêm"):
            st.session_state.activities.append({
                "name": "Hoạt động mới",
                "cycle": 7,
                "start_date": global_start_date,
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

    # Tự động mở rộng số ngày mô phỏng nếu ngày bắt đầu cũ cách xa ngày hiện tại
    days_from_start_to_today = max(0, (datetime.date.today() - global_start_date).days)
    min_recommended_days = max(10, days_from_start_to_today + 15)
    max_slider_days = max(120, min_recommended_days + 30)
    current_saved_days = int(st.session_state.get("total_days", 30))
    slider_default = max(current_saved_days, min(days_from_start_to_today + 30, max_slider_days)) if days_from_start_to_today > 0 else current_saved_days

    total_days = st.slider(
        "Số ngày mô phỏng lịch trình",
        min_value=10,
        max_value=max_slider_days,
        value=slider_default
    )

    if updated_activities != st.session_state.activities:
        st.session_state.activities = updated_activities
        save_activities_db(active_email, st.session_state.activities)
        st.rerun()

    if (
        global_start_date != st.session_state.get("global_start_date")
        or total_days != st.session_state.get("total_days")
    ):
        st.session_state.global_start_date = global_start_date
        st.session_state.total_days = total_days
        save_user_settings(active_email, global_start_date, total_days)
        st.rerun()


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

checkin_logs = st.session_state.get("checkin_logs", {})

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
                st.session_state.checkin_logs[(sel_iso, act_name)] = checked_val
                save_checkin_status(active_email, sel_iso, act_name, checked_val)
                st.rerun()
else:
    st.info("Chưa có hoạt động nào đến hạn trong khoảng ngày mô phỏng.")


# =====================================================================
# PHẦN 6: BẢNG LỊCH TRÌNH CHI TIẾT & PHÂN TẢI TRỌNG
# =====================================================================
st.markdown("---")
st.subheader("📅 Bảng Lịch Trình Chi Tiết & Phân Tải Trọng")
st.caption(f"Hiển thị từ ngày **{global_start_date.strftime('%d/%m/%Y')}** đến **{(global_start_date + datetime.timedelta(days=total_days - 1)).strftime('%d/%m/%Y')}** ({total_days} ngày).")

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
if not get_script_url():
    st.warning("⚠️ Chưa cấu hình APPS_SCRIPT_URL trong Secrets nên số lượt truy cập chưa lưu vào Google Sheets.")
elif st.session_state.get("cloud_sync_ok") is False:
    st.warning(f"⚠️ Lỗi kết nối Google Sheets: {st.session_state.get('cloud_sync_error', '')}")
st.caption(f"Số lượt truy cập: {lay_so_luot_truy_cap()}")
