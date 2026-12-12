"""
Big Move Days — find the dates a ticker moved up or down by X% or more.

Run:
    pip install streamlit yfinance pandas plotly
    streamlit run big_move_days.py
"""
import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Big Move Days", layout="wide")


# ---------- data ----------
@st.cache_data(ttl=3600, show_spinner=False)
def load_prices(ticker: str, start: dt.date, end: dt.date) -> pd.DataFrame:
    # Pull a few extra days before start so the first day has a previous close
    df = yf.download(
        ticker,
        start=start - dt.timedelta(days=10),
        end=end + dt.timedelta(days=1),
        auto_adjust=False,
        progress=False,
    )
    if df.empty:
        return df
    if isinstance(df.columns, pd.MultiIndex):  # newer yfinance returns multi-level columns
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df


def add_moves(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["Prev Close"] = out["Close"].shift(1)
    out["Close→Close %"] = (out["Close"] / out["Prev Close"] - 1) * 100
    out["Open→Close %"] = (out["Close"] / out["Open"] - 1) * 100
    out["Gap %"] = (out["Open"] / out["Prev Close"] - 1) * 100
    out["Intraday Range %"] = (out["High"] / out["Low"] - 1) * 100
    return out.dropna(subset=["Prev Close"])


def filter_moves(df: pd.DataFrame, col: str, direction: str, pct: float) -> pd.DataFrame:
    if direction == "Up":
        mask = df[col] >= pct
    elif direction == "Down":
        mask = df[col] <= -pct
    else:  # Either
        mask = df[col].abs() >= pct
    return df[mask]


# ---------- sidebar ----------
st.sidebar.header("Settings")
ticker = st.sidebar.text_input("Ticker", "QQQ").strip().upper()

period = st.sidebar.selectbox(
    "Period", ["YTD", "1 year", "2 years", "5 years", "10 years", "Max", "Custom"], index=2
)
today = dt.date.today()
if period == "Custom":
    start = st.sidebar.date_input("Start", today - dt.timedelta(days=365))
    end = st.sidebar.date_input("End", today)
else:
    end = today
    start = {
        "YTD": dt.date(today.year, 1, 1),
        "1 year": today - dt.timedelta(days=365),
        "2 years": today - dt.timedelta(days=730),
        "5 years": today - dt.timedelta(days=365 * 5),
        "10 years": today - dt.timedelta(days=365 * 10),
        "Max": dt.date(1970, 1, 1),
    }[period]

direction = st.sidebar.radio("Direction", ["Up", "Down", "Either"], horizontal=True)
pct = st.sidebar.number_input("Move of at least (%)", min_value=0.1, max_value=50.0, value=2.0, step=0.5)

basis = st.sidebar.selectbox(
    "Measure the move as",
    ["Close→Close %", "Open→Close %", "Gap %", "Intraday Range %"],
    help=(
        "Close→Close: today's close vs yesterday's close (the normal daily % change).\n"
        "Open→Close: how much it moved during the session only.\n"
        "Gap: today's open vs yesterday's close.\n"
        "Intraday Range: high vs low of the day (always positive, so use 'Up')."
    ),
)

# ---------- main ----------
st.title("Big Move Days")

if not ticker:
    st.stop()

with st.spinner(f"Loading {ticker}…"):
    raw = load_prices(ticker, start, end)

if raw.empty:
    st.error(f"No data found for {ticker}. Check the symbol.")
    st.stop()

data = add_moves(raw)
data = data[data.index >= pd.Timestamp(start)]
hits = filter_moves(data, basis, direction, pct)

sign = {"Up": "≥ +", "Down": "≤ −", "Either": "± "}[direction]
st.subheader(f"{ticker}: days with {basis.replace(' %', '')} {sign}{pct:g}%")

total_days = len(data)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Matching days", f"{len(hits):,}")
c2.metric("Trading days checked", f"{total_days:,}")
c3.metric("How often", f"{len(hits) / total_days * 100:.1f}%" if total_days else "–",
          help="Share of trading days that matched")
c4.metric("Avg move on those days", f"{hits[basis].mean():+.2f}%" if len(hits) else "–")

if len(hits):
    last = hits.index[-1]
    days_since = (data.index[-1] - last).days
    st.caption(f"Most recent: **{last:%b %d, %Y}** ({hits[basis].iloc[-1]:+.2f}%), "
               f"{days_since} calendar days ago.  Largest: **{hits[basis].abs().idxmax():%b %d, %Y}** "
               f"({hits.loc[hits[basis].abs().idxmax(), basis]:+.2f}%).")

tab_list, tab_chart, tab_year, tab_grid = st.tabs(
    ["📋 Dates", "📈 Chart", "📅 By year", "🔢 Threshold grid"]
)

with tab_list:
    if hits.empty:
        st.info("No days matched. Try a smaller % or a longer period.")
    else:
        show = hits[["Prev Close", "Open", "High", "Low", "Close", "Volume",
                     "Close→Close %", "Open→Close %", "Gap %", "Intraday Range %"]].copy()
        show = show.sort_index(ascending=False)
        show.index = show.index.strftime("%Y-%m-%d (%a)")
        show.index.name = "Date"

        def color(v):
            if pd.isna(v):
                return ""
            return "color: #16a34a" if v > 0 else "color: #dc2626" if v < 0 else ""

        pct_cols = ["Close→Close %", "Open→Close %", "Gap %", "Intraday Range %"]
        st.dataframe(
            show.style.format({**{c: "{:+.2f}%" for c in pct_cols},
                               **{c: "${:,.2f}" for c in ["Prev Close", "Open", "High", "Low", "Close"]},
                               "Volume": "{:,.0f}"})
                .map(color, subset=pct_cols),
            width="stretch",
            height=min(600, 40 + 35 * len(show)),
        )
        st.download_button(
            "Download CSV",
            hits.to_csv().encode(),
            file_name=f"{ticker}_{direction}_{pct:g}pct_{basis.split()[0]}.csv",
            mime="text/csv",
        )

with tab_chart:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=data.index, y=data["Close"], name="Close",
                             line=dict(color="#94a3b8", width=1.5)))
    if len(hits):
        up = hits[hits[basis] > 0]
        dn = hits[hits[basis] < 0]
        fig.add_trace(go.Scatter(x=up.index, y=up["Close"], mode="markers", name="Up day",
                                 marker=dict(color="#16a34a", size=8, symbol="triangle-up"),
                                 customdata=up[basis],
                                 hovertemplate="%{x|%b %d, %Y}<br>Close $%{y:,.2f}<br>Move %{customdata:+.2f}%<extra></extra>"))
        fig.add_trace(go.Scatter(x=dn.index, y=dn["Close"], mode="markers", name="Down day",
                                 marker=dict(color="#dc2626", size=8, symbol="triangle-down"),
                                 customdata=dn[basis],
                                 hovertemplate="%{x|%b %d, %Y}<br>Close $%{y:,.2f}<br>Move %{customdata:+.2f}%<extra></extra>"))
    fig.update_layout(height=520, margin=dict(l=10, r=10, t=30, b=10),
                      legend=dict(orientation="h", y=1.05), yaxis_title="Price ($)")
    st.plotly_chart(fig, width="stretch")

with tab_year:
    yearly = pd.DataFrame({
        "Trading days": data.groupby(data.index.year).size(),
        "Matching days": hits.groupby(hits.index.year).size(),
    }).fillna(0).astype(int)
    yearly["% of days"] = (yearly["Matching days"] / yearly["Trading days"] * 100).round(1)
    yearly.index.name = "Year"
    st.dataframe(yearly.sort_index(ascending=False), width="stretch")
    st.bar_chart(yearly["Matching days"])

with tab_grid:
    st.caption(f"How many days {ticker} moved by at least each % ({basis.replace(' %', '')}), same period.")
    levels = [1, 1.5, 2, 2.5, 3, 4, 5, 7, 10]
    grid = pd.DataFrame({
        "Up days (≥ +%)": [int((data[basis] >= l).sum()) for l in levels],
        "Down days (≤ −%)": [int((data[basis] <= -l).sum()) for l in levels],
    }, index=[f"{l:g}%" for l in levels])
    grid["Up % of days"] = (grid["Up days (≥ +%)"] / total_days * 100).round(1)
    grid["Down % of days"] = (grid["Down days (≤ −%)"] / total_days * 100).round(1)
    grid.index.name = "Move size"
    st.dataframe(grid, width="stretch")

st.caption("Data: Yahoo Finance via yfinance. Closes are split-adjusted, so stock splits don't show as "
           "fake moves. Dividends aren't added back, so the % matches the daily change your broker shows.")
