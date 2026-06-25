"""영업현황 실시간 Streamlit 대시보드."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from utils.data_loader import (
    DATA_DIR,
    get_data_signatures,
    get_data_source_info,
    load_all_data,
)
from utils.file_watch import poll_folder_changes, start_folder_watch
from utils.insights import Insight, generate_insights
from utils.metrics import (
    activity_result_distribution,
    activity_type_distribution,
    compute_kpis,
    customer_grade_distribution,
    customer_type_revenue,
    filter_activity,
    filter_sales,
    group_sum,
    recent_activities,
    rep_positive_rate,
    revenue_by_quarter,
    sort_quarters,
    status_distribution,
    top_customers,
    top_receivables,
)

st.set_page_config(
    page_title="영업현황 대시보드",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _init_session_state() -> None:
    defaults = {
        "upload_sales": None,
        "upload_customer": None,
        "upload_activity": None,
        "folder_mtimes": {},
        "last_refresh": datetime.now(),
        "watch_started": False,
        "data_version": 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _on_folder_change() -> None:
    st.session_state["data_version"] += 1
    st.session_state["last_refresh"] = datetime.now()


def _format_won(amount: float) -> str:
    return f"{amount:,.0f}원"


def _get_uploads() -> dict[str, Any]:
    return {
        "sales": st.session_state.get("upload_sales"),
        "customer": st.session_state.get("upload_customer"),
        "activity": st.session_state.get("upload_activity"),
    }


def _uploads_blob(uploads: dict[str, Any]) -> tuple[tuple[str, bytes], ...]:
    blob: list[tuple[str, bytes]] = []
    for key, uploaded in uploads.items():
        if uploaded is not None:
            blob.append((key, uploaded.getvalue()))
    return tuple(blob)


def _render_insight(insight: Insight) -> None:
    if insight.level == "success":
        st.success(insight.message)
    elif insight.level == "warning":
        st.warning(insight.message)
    else:
        st.info(insight.message)


@st.fragment(run_every=5)
def _poll_file_changes() -> None:
    changed, current = poll_folder_changes(st.session_state["folder_mtimes"])
    st.session_state["folder_mtimes"] = current
    if changed:
        st.session_state["data_version"] += 1
        st.session_state["last_refresh"] = datetime.now()
        st.rerun()


def main() -> None:
    _init_session_state()

    if not st.session_state["watch_started"]:
        start_folder_watch(_on_folder_change)
        st.session_state["watch_started"] = True
        st.session_state["folder_mtimes"] = poll_folder_changes({})[1]

    _poll_file_changes()

    st.title("📊 영업현황 실시간 대시보드")
    st.caption(f"데이터 폴더: `{DATA_DIR}`")

    with st.sidebar:
        st.header("데이터")
        st.session_state["upload_sales"] = st.file_uploader(
            "매출 데이터 (CSV/Excel)",
            type=["csv", "xlsx", "xls"],
            key="uploader_sales",
        )
        st.session_state["upload_customer"] = st.file_uploader(
            "고객 데이터 (CSV/Excel)",
            type=["csv", "xlsx", "xls"],
            key="uploader_customer",
        )
        st.session_state["upload_activity"] = st.file_uploader(
            "영업활동 데이터 (CSV/Excel)",
            type=["csv", "xlsx", "xls"],
            key="uploader_activity",
        )

        uploads = _get_uploads()
        source_info = get_data_source_info(uploads)
        st.markdown("**데이터 소스**")
        for label, src in source_info.items():
            st.write(f"- {label}: `{src}`")

        st.divider()
        st.markdown("**실시간 감시**")
        st.success("폴더 감시 활성")
        st.caption(f"마지막 갱신: {st.session_state['last_refresh'].strftime('%Y-%m-%d %H:%M:%S')}")

        if st.button("지금 새로고침", use_container_width=True):
            st.session_state["data_version"] += 1
            st.session_state["last_refresh"] = datetime.now()
            st.cache_data.clear()
            st.rerun()

    uploads = _get_uploads()
    signature = get_data_signatures(uploads) + f"|v{st.session_state['data_version']}"
    data = load_all_data(signature, _uploads_blob(uploads))
    sales_raw = data["sales"]
    customer_raw = data["customer"]
    activity_raw = data["activity"]

    if sales_raw.empty and customer_raw.empty and activity_raw.empty:
        st.error("데이터 파일을 찾을 수 없습니다. 폴더에 CSV/Excel을 배치하거나 업로드해 주세요.")
        return

    with st.sidebar:
        st.header("필터")

        quarters = (
            sort_quarters(sales_raw["분기"].dropna().unique().tolist())
            if not sales_raw.empty and "분기" in sales_raw.columns
            else []
        )
        selected_quarters = (
            st.multiselect("분기", quarters, default=quarters, key="filter_quarters")
            if quarters
            else []
        )

        regions = (
            sorted(sales_raw["지역"].dropna().unique().tolist())
            if not sales_raw.empty and "지역" in sales_raw.columns
            else []
        )
        selected_regions = (
            st.multiselect("지역", regions, default=regions, key="filter_regions") if regions else []
        )

        customer_types = (
            sorted(sales_raw["거래처유형"].dropna().unique().tolist())
            if not sales_raw.empty and "거래처유형" in sales_raw.columns
            else []
        )
        selected_customer_types = (
            st.multiselect("거래처유형", customer_types, default=customer_types, key="filter_ctypes")
            if customer_types
            else []
        )

        sales_reps = (
            sorted(sales_raw["담당영업"].dropna().unique().tolist())
            if not sales_raw.empty and "담당영업" in sales_raw.columns
            else []
        )
        selected_sales_reps = (
            st.multiselect("담당영업", sales_reps, default=sales_reps, key="filter_reps")
            if sales_reps
            else []
        )

        product_groups = (
            sorted(sales_raw["제품군"].dropna().unique().tolist())
            if not sales_raw.empty and "제품군" in sales_raw.columns
            else []
        )
        selected_product_groups = (
            st.multiselect("제품군", product_groups, default=product_groups, key="filter_products")
            if product_groups
            else []
        )

        statuses = (
            sorted(sales_raw["수주상태"].dropna().unique().tolist())
            if not sales_raw.empty and "수주상태" in sales_raw.columns
            else []
        )
        selected_statuses = (
            st.multiselect("수주상태", statuses, default=statuses, key="filter_statuses")
            if statuses
            else []
        )

    sales = filter_sales(
        sales_raw,
        quarters=selected_quarters or None,
        regions=selected_regions or None,
        customer_types=selected_customer_types or None,
        sales_reps=selected_sales_reps or None,
        product_groups=selected_product_groups or None,
        statuses=selected_statuses or None,
    )
    activity = filter_activity(
        activity_raw,
        sales_reps=selected_sales_reps or None,
    )

    kpis = compute_kpis(sales)

    col1, col2, col3, col4, col5, col6 = st.columns(6)
    col1.metric("총 매출금액", _format_won(kpis["total_revenue"]))
    col2.metric("총 수주금액", _format_won(kpis["total_order_amount"]))
    col3.metric("미수금 합계", _format_won(kpis["total_receivable"]))
    col4.metric("거래 건수", f"{kpis['transaction_count']:,}건")
    col5.metric("진행중", f"{kpis['in_progress_count']:,}건")
    qoq = kpis["qoq_revenue_change"]
    if qoq is not None:
        col6.metric("전분기 매출 증감", f"{qoq:+.1f}%")
    else:
        col6.metric("취소율", f"{kpis['cancel_rate']:.1f}%")

    st.subheader("💡 자동 인사이트")
    insights = generate_insights(sales, customer_raw, activity)
    if insights:
        insight_cols = st.columns(min(len(insights), 3))
        for idx, insight in enumerate(insights):
            with insight_cols[idx % 3]:
                _render_insight(insight)
    else:
        st.info("표시할 인사이트가 없습니다. 필터 조건을 확인해 주세요.")

    tab_sales, tab_customer, tab_activity, tab_detail = st.tabs(
        ["매출 현황", "고객 분석", "영업 활동", "상세 데이터"]
    )

    with tab_sales:
        if sales.empty:
            st.warning("필터 조건에 맞는 매출 데이터가 없습니다.")
        else:
            c1, c2 = st.columns(2)
            quarterly = revenue_by_quarter(sales)
            with c1:
                fig = px.line(
                    quarterly,
                    x="분기",
                    y="매출금액",
                    markers=True,
                    title="분기별 매출 추이",
                    labels={"매출금액": "매출금액(원)", "분기": "분기"},
                )
                fig.update_layout(yaxis_tickformat=",")
                st.plotly_chart(fig, use_container_width=True)

            with c2:
                region_df = group_sum(sales, "지역")
                fig = px.bar(
                    region_df,
                    x="지역",
                    y="매출금액",
                    title="지역별 매출",
                    labels={"매출금액": "매출금액(원)"},
                )
                fig.update_layout(yaxis_tickformat=",")
                st.plotly_chart(fig, use_container_width=True)

            c3, c4 = st.columns(2)
            with c3:
                product_df = group_sum(sales, "제품군")
                fig = px.bar(
                    product_df,
                    x="제품군",
                    y="매출금액",
                    title="제품군별 매출",
                    labels={"매출금액": "매출금액(원)"},
                )
                fig.update_layout(yaxis_tickformat=",")
                st.plotly_chart(fig, use_container_width=True)

            with c4:
                rep_df = group_sum(sales, "담당영업")
                fig = px.bar(
                    rep_df,
                    x="담당영업",
                    y="매출금액",
                    title="담당영업별 매출",
                    labels={"매출금액": "매출금액(원)"},
                )
                fig.update_layout(yaxis_tickformat=",")
                st.plotly_chart(fig, use_container_width=True)

            c5, c6 = st.columns(2)
            with c5:
                status_df = status_distribution(sales)
                fig = px.pie(
                    status_df,
                    names="수주상태",
                    values="건수",
                    title="수주상태 분포",
                    hole=0.4,
                )
                st.plotly_chart(fig, use_container_width=True)

            with c6:
                recv_df = top_receivables(sales)
                if recv_df.empty:
                    st.info("미수금이 있는 거래처가 없습니다.")
                else:
                    fig = px.bar(
                        recv_df,
                        x="거래처명",
                        y="미수금",
                        title="미수금 TOP 10",
                        labels={"미수금": "미수금(원)"},
                    )
                    fig.update_layout(xaxis_tickangle=-30, yaxis_tickformat=",")
                    st.plotly_chart(fig, use_container_width=True)

    with tab_customer:
        if customer_raw.empty:
            st.warning("고객 데이터가 없습니다.")
        else:
            c1, c2 = st.columns(2)
            with c1:
                grade_df = customer_grade_distribution(customer_raw)
                fig = px.pie(
                    grade_df,
                    names="등급",
                    values="건수",
                    title="고객 등급 분포",
                )
                st.plotly_chart(fig, use_container_width=True)

            with c2:
                type_df = customer_type_revenue(customer_raw)
                fig = px.bar(
                    type_df,
                    x="거래처유형",
                    y="누적매출",
                    title="거래처유형별 누적매출",
                    labels={"누적매출": "누적매출(원)"},
                )
                fig.update_layout(yaxis_tickformat=",")
                st.plotly_chart(fig, use_container_width=True)

            st.subheader("누적매출 TOP 거래처")
            st.dataframe(
                top_customers(customer_raw)[
                    ["거래처명", "거래처유형", "지역", "등급", "담당자명", "누적매출"]
                ],
                use_container_width=True,
                hide_index=True,
            )

            vip_df = customer_raw[customer_raw["등급"] == "VIP"] if "등급" in customer_raw.columns else pd.DataFrame()
            st.subheader("VIP 고객")
            if vip_df.empty:
                st.info("VIP 고객이 없습니다.")
            else:
                st.dataframe(
                    vip_df[["거래처명", "거래처유형", "지역", "담당자명", "누적매출"]],
                    use_container_width=True,
                    hide_index=True,
                )

    with tab_activity:
        if activity.empty:
            st.warning("필터 조건에 맞는 영업활동 데이터가 없습니다.")
        else:
            c1, c2 = st.columns(2)
            with c1:
                type_df = activity_type_distribution(activity)
                fig = px.bar(
                    type_df,
                    x="활동유형",
                    y="건수",
                    title="활동유형별 건수",
                )
                st.plotly_chart(fig, use_container_width=True)

            with c2:
                result_df = activity_result_distribution(activity)
                fig = px.pie(
                    result_df,
                    names="활동결과",
                    values="건수",
                    title="활동결과 분포",
                )
                st.plotly_chart(fig, use_container_width=True)

            rep_rate_df = rep_positive_rate(activity)
            fig = px.bar(
                rep_rate_df,
                x="담당영업",
                y="긍정률",
                text="긍정률",
                title="담당영업별 긍정률",
                labels={"긍정률": "긍정률(%)"},
            )
            fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            st.plotly_chart(fig, use_container_width=True)

            recent_df = recent_activities(activity, days=30)
            st.subheader("최근 30일 영업 활동")
            if recent_df.empty:
                st.info("최근 30일 활동이 없습니다.")
            else:
                display_cols = [
                    c
                    for c in ["활동일", "거래처명", "담당영업", "활동유형", "활동결과", "다음액션"]
                    if c in recent_df.columns
                ]
                st.dataframe(
                    recent_df[display_cols],
                    use_container_width=True,
                    hide_index=True,
                )

    with tab_detail:
        st.subheader("매출 상세")
        if sales.empty:
            st.info("표시할 매출 데이터가 없습니다.")
        else:
            st.dataframe(sales, use_container_width=True, hide_index=True)
            st.download_button(
                "매출 CSV 다운로드",
                sales.to_csv(index=False).encode("utf-8-sig"),
                file_name="filtered_sales.csv",
                mime="text/csv",
            )

        st.subheader("영업활동 상세")
        if activity.empty:
            st.info("표시할 영업활동 데이터가 없습니다.")
        else:
            st.dataframe(activity, use_container_width=True, hide_index=True)
            st.download_button(
                "영업활동 CSV 다운로드",
                activity.to_csv(index=False).encode("utf-8-sig"),
                file_name="filtered_activity.csv",
                mime="text/csv",
            )


if __name__ == "__main__":
    main()
