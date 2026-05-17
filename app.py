import streamlit as st
import sqlite3
import pandas as pd
import plotly.express as px
from datetime import date, timedelta
import bcrypt
from typing import Optional

# -------------------- Streamlit setup --------------------
st.set_page_config(page_title="Expense Tracker", page_icon="💸", layout="wide")

# Colorful theme
px.defaults.template = "plotly_white"
PALETTE = [
    "#2563eb", "#10b981", "#ef4444", "#f59e0b", "#8b5cf6",
    "#06b6d4", "#dc2626", "#22c55e", "#a855f7", "#14b8a6"
]
px.defaults.color_discrete_sequence = PALETTE

# Simple CSS
CARD_CSS = """
<style>
  .dash-card { border:1px solid #eaeaea; border-radius:12px; padding:16px 20px; background:#fff; box-shadow: 0 1px 2px rgba(0,0,0,.04); }
  .dash-title { font-size: 28px; font-weight: 800; margin-bottom: 10px; }
  .muted { color:#6b7280; }
  .kpi-big { font-size: 40px; font-weight: 800; line-height:1.1; margin: 2px 0 6px 0; }
  .kpi { font-size: 22px; font-weight: 800; }
  .hr-light { border-top:1px solid #efefef; margin: 8px 0 12px 0; }
</style>
"""
st.markdown(CARD_CSS, unsafe_allow_html=True)

# -------------------- DB setup --------------------
conn = sqlite3.connect("expense.db", check_same_thread=False)
conn.row_factory = sqlite3.Row

def init_db():
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password BLOB NOT NULL,
        currency TEXT DEFAULT 'USD',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        is_income INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, name, is_income),
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    )""")
    cur.execute("""
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        category_id INTEGER,
        amount REAL NOT NULL CHECK(amount >= 0),
        kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
        occurred_at TEXT NOT NULL,
        note TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(category_id) REFERENCES categories(id) ON DELETE SET NULL
    )""")
    conn.commit()

def hash_pw(p: str) -> bytes:
    return bcrypt.hashpw(p.encode("utf-8"), bcrypt.gensalt())

def verify_pw(p: str, h: bytes) -> bool:
    return bcrypt.checkpw(p.encode("utf-8"), h)

def ensure_default_categories(user_id: int):
    defaults = [
        ("Food", 0), ("Transport", 0), ("Bills", 0),
        ("Entertainment", 0), ("Others", 0), ("Salary", 1)
    ]
    cur = conn.cursor()
    for name, inc in defaults:
        cur.execute(
            "INSERT OR IGNORE INTO categories (user_id, name, is_income) VALUES (?,?,?)",
            (user_id, name, inc)
        )
    conn.commit()

def create_user(username: str, password: str, currency: str = "USD"):
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (username, password, currency) VALUES (?,?,?)",
            (username.strip(), hash_pw(password), currency)
        )
        conn.commit()
        uid = cur.lastrowid
        ensure_default_categories(uid)
        return uid
    except sqlite3.IntegrityError:
        return None

def get_user(username: str):
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = ?", (username.strip(),))
    return cur.fetchone()

def get_categories(user_id: int, is_income: Optional[int] = None):
    cur = conn.cursor()
    if is_income is None:
        cur.execute(
            "SELECT id, name, is_income FROM categories WHERE user_id=? ORDER BY is_income, name",
            (user_id,)
        )
    else:
        cur.execute(
            "SELECT id, name FROM categories WHERE user_id=? AND is_income=? ORDER BY name",
            (user_id, is_income)
        )
    return cur.fetchall()

def add_category(user_id: int, name: str, is_income: bool):
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO categories (user_id, name, is_income) VALUES (?,?,?)",
            (user_id, name.strip(), 1 if is_income else 0)
        )
        conn.commit()
        return True, None
    except sqlite3.IntegrityError:
        return False, "Category already exists."

def add_transaction(user_id: int, kind: str, amount: float, happened: date, category_id: Optional[int], note: str):
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO transactions (user_id, category_id, amount, kind, occurred_at, note)
        VALUES (?,?,?,?,?,?)
    """, (user_id, category_id, amount, kind, happened.isoformat(), note.strip()))
    conn.commit()

def df_transactions(user_id: int, start: Optional[date] = None, end: Optional[date] = None, kind: Optional[str] = None):
    sql = """
    SELECT t.id, t.kind, t.amount, t.occurred_at, IFNULL(c.name,'Uncategorized') AS category, t.note
    FROM transactions t
    LEFT JOIN categories c ON c.id = t.category_id
    WHERE t.user_id = ?
    """
    params = [user_id]
    if start:
        sql += " AND date(t.occurred_at) >= date(?)"
        params.append(start.isoformat())
    if end:
        sql += " AND date(t.occurred_at) <= date(?)"
        params.append(end.isoformat())
    if kind in ("income", "expense"):
        sql += " AND t.kind = ?"
        params.append(kind)
    sql += " ORDER BY date(t.occurred_at) DESC"

    df = pd.read_sql_query(sql, conn, params=params)
    if not df.empty:
        df["occurred_at"] = pd.to_datetime(df["occurred_at"]).dt.date
    return df

# -------------------- App state --------------------
init_db()
if "user" not in st.session_state:
    st.session_state.user = None

# -------------------- Sidebar: Auth --------------------
with st.sidebar:
    st.title("💸 Expense Tracker")
    if st.session_state.user:
        st.success(f"Signed in as @{st.session_state.user['username']}")
        if st.button("Logout", use_container_width=True):
            st.session_state.user = None
            st.rerun()
    else:
        auth_tabs = st.tabs(["Login", "Register"])

        with auth_tabs[0]:
            with st.form("login_form"):
                u = st.text_input("Username")
                p = st.text_input("Password", type="password")
                ok = st.form_submit_button("Login")
            if ok:
                row = get_user(u)
                if row and verify_pw(p, row["password"]):
                    st.session_state.user = {"id": row["id"], "username": row["username"], "currency": row["currency"]}
                    ensure_default_categories(row["id"])
                    st.rerun()
                else:
                    st.error("Invalid username or password.")

        with auth_tabs[1]:
            with st.form("register_form"):
                u2 = st.text_input("Username", placeholder="e.g. ananya")
                ccy = st.selectbox("Currency", ["INR", "USD", "EUR", "GBP"])
                p1 = st.text_input("Password", type="password")
                p2 = st.text_input("Confirm password", type="password")
                create = st.form_submit_button("Create account")
            if create:
                if len(u2.strip()) < 3:
                    st.error("Username should be at least 3 characters.")
                elif p1 != p2:
                    st.error("Passwords do not match.")
                else:
                    uid = create_user(u2, p1, ccy)
                    if uid:
                        st.session_state.user = {"id": uid, "username": u2.strip(), "currency": ccy}
                        st.success("Account created!")
                        st.rerun()
                    else:
                        st.error("Username already exists.")

# -------------------- Main content --------------------
if not st.session_state.user:
    st.info("Log in or register from the sidebar to start tracking expenses.")
    st.stop()

uid = st.session_state.user["id"]
ccy = st.session_state.user["currency"]
symbol = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(ccy, "₹")

# Main tabs
tabs = st.tabs(["Dashboard", "Add transaction", "Transactions", "Categories"])

# ==========================
# Dashboard
# ==========================
with tabs[0]:
    today = date.today()
    st.markdown("<div class='dash-title'>Expense Dashboard</div>", unsafe_allow_html=True)

    # Filters
    f1, f2, f3 = st.columns([1.2, 1.8, 2.0])

    with f1:
        quick = st.radio(
            "Quick range",
            ["Last 7 days", "Last 15 days", "Last 30 days", "This month", "Last month", "Custom"],
            index=0, horizontal=True
        )

    with f2:
        if quick == "Custom":
            default_range = [today - timedelta(days=7), today]
            rng = st.date_input("Date range", default_range, key="dash_range")
            if isinstance(rng, list) and len(rng) == 2:
                start, end = rng
            else:
                start, end = default_range
        elif quick == "This month":
            start = today.replace(day=1)
            end = today
        elif quick == "Last month":
            first_this = today.replace(day=1)
            end = first_this - timedelta(days=1)
            start = end.replace(day=1)
        else:
            days = int(quick.split()[1])
            start, end = today - timedelta(days=days - 1), today

        kind_filter = st.radio("Type", ["Expense", "Income", "All"], horizontal=True, key="dash_kind")
        kf = None if kind_filter == "All" else kind_filter.lower()

    with f3:
        cats_all = get_categories(uid, None)
        def _cat_rows():
            if kf == "income":
                return [c for c in cats_all if c["is_income"] == 1]
            if kf == "expense":
                return [c for c in cats_all if c["is_income"] == 0]
            return list(cats_all)
        cat_names = [c["name"] for c in _cat_rows()]
        chosen_cats = st.multiselect("Categories", options=cat_names, default=[], key="dash_cats")

    # Data
    df = df_transactions(uid, start, end, kf)
    if chosen_cats:
        df = df[df["category"].isin(chosen_cats)]

    # KPIs row
    total_exp = float(df[df["kind"] == "expense"]["amount"].sum()) if not df.empty else 0.0
    total_inc = float(df[df["kind"] == "income"]["amount"].sum()) if not df.empty else 0.0
    net = total_inc - total_exp
    k1, k2, k3 = st.columns(3)
    for col, label, value, color in [
        (k1, "Total Expense", total_exp, "#ef4444"),
        (k2, "Total Income", total_inc, "#10b981"),
        (k3, "Net", net, "#2563eb"),
    ]:
        with col:
            st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
            st.markdown(f"<div class='muted'>{label}</div>", unsafe_allow_html=True)
            st.markdown(f"<div class='kpi-big' style='color:{color}'>{symbol} {value:,.2f}</div>", unsafe_allow_html=True)
            st.markdown("</div>", unsafe_allow_html=True)

    # Row A: Stacked area (Income vs Expense over time)
    st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
    st.markdown("<div class='muted'>Income vs Expense over time</div>", unsafe_allow_html=True)
    if df.empty:
        st.info("No data in this period.")
    else:
        # Build complete day index
        day_index = pd.Index([d.date() for d in pd.date_range(start, end, freq="D")], name="occurred_at")
        g = df.groupby(["occurred_at", "kind"])["amount"].sum().reset_index()
        pivot = g.pivot(index="occurred_at", columns="kind", values="amount").reindex(day_index, fill_value=0.0)
        pivot = pivot.rename_axis(None, axis=1)
        for col in ["expense", "income"]:
            if col not in pivot.columns:
                pivot[col] = 0.0
        area_df = pivot.reset_index().rename(columns={"occurred_at": "day"})
        area_long = area_df.melt(id_vars="day", value_vars=["expense", "income"], var_name="type", value_name="amount")
        fig_area = px.area(
            area_long, x="day", y="amount", color="type",
            color_discrete_map={"expense": "#ef4444", "income": "#10b981"},
        )
        fig_area.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=320)
        st.plotly_chart(fig_area, use_container_width=True, key="area_inc_exp")
    st.markdown("</div>", unsafe_allow_html=True)

    # Row B: Top categories + Treemap + Donut
    b1, b2, b3 = st.columns([1.2, 1.2, 1])
    d_exp = df[df["kind"] == "expense"]
    d_inc = df[df["kind"] == "income"]

    with b1:
        st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
        st.markdown("<div class='muted'>Top Categories (by amount)</div>", unsafe_allow_html=True)
        target = d_exp if kf != "income" else d_inc
        if target.empty:
            st.info("No category data.")
        else:
            top = (
                target.groupby("category", as_index=False)["amount"]
                .sum()
                .sort_values("amount", ascending=False)
                .head(10)
            )
            fig_barh = px.bar(
                top, x="amount", y="category", orientation="h", text="amount",
                color="category", color_discrete_sequence=PALETTE
            )
            fig_barh.update_traces(texttemplate="%{text:.2s}", textposition="outside", cliponaxis=False)
            fig_barh.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=360, showlegend=False)
            st.plotly_chart(fig_barh, use_container_width=True, key="bar_top_categories")
        st.markdown("</div>", unsafe_allow_html=True)

    with b2:
        st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
        st.markdown("<div class='muted'>Category Treemap</div>", unsafe_allow_html=True)
        target = d_exp if kf != "income" else d_inc
        if target.empty:
            st.info("No data.")
        else:
            treedata = target.groupby("category", as_index=False)["amount"].sum()
            fig_tree = px.treemap(
                treedata, path=["category"], values="amount",
                color="amount", color_continuous_scale="Tealrose"
            )
            fig_tree.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=360)
            st.plotly_chart(fig_tree, use_container_width=True, key="treemap_categories")
        st.markdown("</div>", unsafe_allow_html=True)

    with b3:
        st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
        st.markdown("<div class='muted'>Expense by Category (donut)</div>", unsafe_allow_html=True)
        if d_exp.empty:
            st.info("No expense data.")
        else:
            donut = d_exp.groupby("category", as_index=False)["amount"].sum()
            fig_donut = px.pie(donut, names="category", values="amount", hole=0.6, color_discrete_sequence=PALETTE)
            total_expense = donut["amount"].sum()
            fig_donut.add_annotation(text=f"{symbol} {total_expense:,.0f}", x=0.5, y=0.5, showarrow=False, font=dict(size=16))
            fig_donut.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=360, showlegend=False)
            st.plotly_chart(fig_donut, use_container_width=True, key="donut_expense_by_cat")
        st.markdown("</div>", unsafe_allow_html=True)

    # Row C: Distribution and Heatmap
    c1, c2 = st.columns([1.3, 1.7])

    with c1:
        st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
        st.markdown("<div class='muted'>Expense distribution by category (box plot)</div>", unsafe_allow_html=True)
        if d_exp.empty:
            st.info("No expense data.")
        else:
            # Filter categories with at least 3 transactions for meaningful box
            counts = d_exp.groupby("category")["amount"].count().reset_index().rename(columns={"amount": "n"})
            valid_cats = counts[counts["n"] >= 3]["category"].tolist()
            d_box = d_exp[d_exp["category"].isin(valid_cats)] if valid_cats else d_exp
            fig_box = px.box(d_box, x="category", y="amount", color="category", points="outliers")
            fig_box.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=360, showlegend=False)
            st.plotly_chart(fig_box, use_container_width=True, key="box_expense_by_cat")
        st.markdown("</div>", unsafe_allow_html=True)

    with c2:
        st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
        st.markdown("<div class='muted'>Expense intensity: week vs day-of-week</div>", unsafe_allow_html=True)
        if d_exp.empty:
            st.info("No expense data.")
        else:
            # FIX: no .to_series(); handle all pandas versions safely
            dt_series = pd.to_datetime(d_exp["occurred_at"])
            iso = dt_series.dt.isocalendar()  # returns year, week, day (DataFrame-like)
            heat_df = pd.DataFrame({
                "iso_year": iso.year.astype(int),
                "iso_week": iso.week.astype(int),
                "dow": dt_series.dt.day_name(),
                "amount": d_exp["amount"].values
            })
            heat_agg = heat_df.groupby(["iso_year", "iso_week", "dow"], as_index=False)["amount"].sum()
            # Make a stable week label with year
            heat_agg["week_label"] = heat_agg["iso_year"].astype(str) + "-W" + heat_agg["iso_week"].astype(str).str.zfill(2)
            ordered = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
            heat_agg["dow"] = pd.Categorical(heat_agg["dow"], categories=ordered, ordered=True)
            heat_agg = heat_agg.sort_values(["iso_year", "iso_week", "dow"])

            fig_heat = px.density_heatmap(
                heat_agg, x="week_label", y="dow", z="amount", color_continuous_scale="Blues"
            )
            fig_heat.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=360, coloraxis_colorbar=dict(title="Amount"))
            st.plotly_chart(fig_heat, use_container_width=True, key="heatmap_week_dow")
        st.markdown("</div>", unsafe_allow_html=True)

# ==========================
# Add transaction
# ==========================
with tabs[1]:
    st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
    st.markdown("<div class='muted'>Add transaction</div>", unsafe_allow_html=True)

    col1, col2 = st.columns([1, 1])
    with col1:
        k = st.radio("Type", ["expense", "income"], horizontal=True, key="add_kind")
        amt = st.number_input("Amount", min_value=0.0, step=10.0, format="%.2f", key="add_amt")
        dt_val = st.date_input("Date", value=date.today(), key="add_date")
    with col2:
        cats = get_categories(uid, 1 if k == "income" else 0)
        options = ["Uncategorized"] + [c["name"] for c in cats]
        sel = st.selectbox("Category", options, key="add_cat")
        note = st.text_input("Note", placeholder="optional", key="add_note")

    if st.button("Save", key="add_save"):
        cat_id = None
        if sel != "Uncategorized":
            for c in cats:
                if c["name"] == sel:
                    cat_id = c["id"]
                    break
        if amt <= 0:
            st.error("Amount must be greater than 0.")
        else:
            add_transaction(uid, k, amt, dt_val, cat_id, note)
            st.success("Saved!")
            st.balloons()

    st.markdown("</div>", unsafe_allow_html=True)

# ==========================
# Transactions
# ==========================
with tabs[2]:
    st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
    st.markdown("<div class='muted'>Transactions</div>", unsafe_allow_html=True)

    colA, colB = st.columns([1.2, 1])
    with colA:
        list_kind = st.selectbox("Type", ["All", "Expense", "Income"], index=0, key="list_kind")
    with colB:
        rng = st.date_input("Range", [date.today() - timedelta(days=30), date.today()], key="list_range")

    s, e = (rng if isinstance(rng, list) and len(rng) == 2 else [None, None])
    list_kf = None if list_kind == "All" else list_kind.lower()

    dfx = df_transactions(uid, s, e, list_kf)
    st.dataframe(dfx, use_container_width=True, height=380)

    if not dfx.empty:
        csv = dfx.to_csv(index=False).encode("utf-8")
        st.download_button("Download CSV", data=csv, file_name="transactions.csv", mime="text/csv", key="dl_csv")

    st.markdown("</div>", unsafe_allow_html=True)

# ==========================
# Categories
# ==========================
with tabs[3]:
    st.markdown("<div class='dash-card'>", unsafe_allow_html=True)
    st.markdown("<div class='muted'>Categories</div>", unsafe_allow_html=True)

    col1, col2 = st.columns([1.2, 1])
    with col1:
        name = st.text_input("New category name", key="cat_new_name")
    with col2:
        inc = st.checkbox("Income category?", value=False, key="cat_new_inc")

    if st.button("Add category", key="cat_add_btn"):
        if not name.strip():
            st.error("Please enter a name.")
        else:
            ok, msg = add_category(uid, name, inc)
            st.success("Added!") if ok else st.error(msg or "Failed")

    rows = get_categories(uid)
    if rows:
        cats_df = pd.DataFrame(rows, columns=["id", "name", "is_income"])
        cats_df["type"] = cats_df["is_income"].map({0: "Expense", 1: "Income"})
        st.dataframe(cats_df[["name", "type"]], use_container_width=True, height=260)
    else:
        st.info("No categories yet.")

    st.markdown("</div>", unsafe_allow_html=True)