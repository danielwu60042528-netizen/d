from dataclasses import dataclass
from typing import Dict, Optional
import pandas as pd
import streamlit as st


@dataclass
class EmissionFactor:
    name: str
    scope: int
    category: str
    unit: str
    co2: float = 0.0
    ch4: float = 0.0
    n2o: float = 0.0
    gwp: Optional[float] = None


class CarbonCalculator:

    def __init__(self, year: int):
        self.year = year
        self.gwp = {"CO2": 1.0, "CH4": 27.9, "N2O": 273.0}

    def calc_standard(self, amount: float, f: EmissionFactor) -> float:
        if f.gwp is not None:
            return round((amount * f.gwp) / 1000, 6)
        total_kg = amount * (
            f.co2 * self.gwp["CO2"]
            + f.ch4 * self.gwp["CH4"]
            + f.n2o * self.gwp["N2O"]
        )
        return round(total_kg / 1000, 6)

    def calc_fgas(
        self, kg: float, gwp: float, util: float, dre: float
    ) -> float:
        escape = max(0.0, 1.0 - (util * dre))
        return round((kg * escape * gwp) / 1000, 6)

    def calc_mass_balance(
        self, in_w: float, in_c: float, out_w: float, out_c: float
    ) -> float:
        net_c = max(0.0, (in_w * in_c) - (out_w * out_c))
        return round(net_c * (44.0 / 12.0), 6)

    def calc_septic(self, emp: int, days: int = 250) -> float:
        ch4_kg = (emp * days * (8.0 / 24.0)) * 0.04 * 0.6 * 0.5
        return round((ch4_kg * self.gwp["CH4"]) / 1000, 6)

    def calc_elec(
        self, total_kwh: float, green_kwh: float, factor: float
    ) -> tuple:
        loc_t = round((total_kwh * factor) / 1000, 6)
        mkt_t = round((max(0.0, total_kwh - green_kwh) * factor) / 1000, 6)
        return loc_t, mkt_t

    def calc_pcaf(
        self, outstanding: float, evic: float, investee_co2: float
    ) -> float:
        return (
            0.0
            if evic <= 0
            else round((outstanding / evic) * investee_co2, 6)
        )


FACTORS = {
    "車用汽油(移動源) [公升]": EmissionFactor(
        "車用汽油", 1, "移動燃燒", "公升", 2.2631, 0.0008, 0.00026
    ),
    "車用柴油(移動源) [公升]": EmissionFactor(
        "車用柴油", 1, "移動燃燒", "公升", 2.6060, 0.00014, 0.00014
    ),
    "柴油(固定源發電機) [公升]": EmissionFactor(
        "柴油(固定)", 1, "固定燃燒", "公升", 2.6060, 0.0001, 0.00002
    ),
    "天然氣 NG(鍋爐) [立方公尺]": EmissionFactor(
        "天然氣", 1, "固定燃燒", "立方公尺", 1.8790, 0.00003, 0.000003
    ),
    "冷媒 R-410A [公斤]": EmissionFactor(
        "冷媒 R-410A", 1, "逸散排放", "公斤", gwp=2088.0
    ),
    "冷媒 R-134a [公斤]": EmissionFactor(
        "冷媒 R-134a", 1, "逸散排放", "公斤", gwp=1430.0
    ),
    "冷媒 R-32 [公斤]": EmissionFactor(
        "冷媒 R-32", 1, "逸散排放", "公斤", gwp=675.0
    ),
}


def save_row(
    year: int,
    note: str,
    scope: str,
    cat: str,
    mat: str,
    data: str,
    ton: float,
):
    st.session_state.records.append({
        "年度": year,
        "廠區備註": note,
        "範疇": scope,
        "排放類別": cat,
        "物質項目": mat,
        "活動數據": data,
        "排放量(公噸CO2e)": ton,
    })


def tab_general(engine: CarbonCalculator, year: int):
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("範疇一：燃料燃燒與冷媒")
        mat_key = st.selectbox("選擇物質", list(FACTORS.keys()))
        f_obj = FACTORS[mat_key]
        note1 = st.text_input("設備/廠區備註", value="總部設備")
        amt = st.number_input(
            f"活動數據 ({f_obj.unit})", min_value=0.0, value=100.0
        )
        if st.button("加入範疇一排放源"):
            ton = engine.calc_standard(amt, f_obj)
            save_row(
                year,
                note1,
                "範疇一",
                f_obj.category,
                f_obj.name,
                f"{amt} {f_obj.unit}",
                ton,
            )
            st.success(f"已加入：{f_obj.name} ({ton} 公噸)")

    with c2:
        st.subheader("範疇一：員工化糞池逸散")
        note2 = st.text_input("廠區名稱", value="全公司據點")
        emp = st.number_input("員工人數", min_value=1, value=150)
        days = st.number_input("全年上班天數", min_value=1, value=250)
        if st.button("加入化糞池計算"):
            ton = engine.calc_septic(emp, days)
            save_row(
                year,
                note2,
                "範疇一",
                "逸散排放(化糞池)",
                "員工生活污水",
                f"{emp}人/{days}天",
                ton,
            )
            st.success(f"已加入化糞池排放：{ton} 公噸")

    st.divider()
    st.subheader("範疇二：外購電力雙軌計算")
    e1, e2, e3, e4 = st.columns(4)
    note3 = e1.text_input("電號備註", value="總部電表")
    tot_kwh = e2.number_input("總用電度數(kWh)", min_value=0.0, value=250000.0)
    grn_kwh = e3.number_input("綠電憑證(kWh)", min_value=0.0, value=50000.0)
    g_fac = e4.number_input("電力排碳係數", value=0.494, format="%.4f")
    if st.button("加入外購電力紀錄"):
        loc_t, mkt_t = engine.calc_elec(tot_kwh, grn_kwh, g_fac)
        save_row(
            year,
            note3,
            "範疇二",
            "外購電力",
            f"電力(地點:{loc_t}t/市場:{mkt_t}t)",
            f"總用電{tot_kwh}度",
            mkt_t,
        )
        st.success(f"已加入電力：地點別 {loc_t}t | 市場別 {mkt_t}t")


def tab_industry(engine: CarbonCalculator, year: int, ind: str):
    st.info(f"目前產業模組：**{ind}**")
    if ind == "半導體與光電電子業":
        gwp_map = {"SF6 (24300)": 24300.0, "NF3 (17400)": 17400.0}
        fgas = st.selectbox("含氟氣體", list(gwp_map.keys()))
        kg = st.number_input("用量 (kg)", min_value=0.0, value=20.0)
        util = st.slider("尾氣設備使用率 (%)", 0, 100, 95) / 100.0
        dre = st.slider("破壞去除率 DRE (%)", 0, 100, 90) / 100.0
        if st.button("加入含氟氣體排放"):
            ton = engine.calc_fgas(kg, gwp_map[fgas], util, dre)
            save_row(
                year, "無塵室製程", "範疇一", "製程排放", fgas, f"{kg}kg", ton
            )
            st.success(f"已加入製程排放：{ton} 公噸")

    elif ind == "傳統製造業":
        proc = st.text_input("製程名稱", value="電弧爐還原")
        in_w = st.number_input("投入原料重(公噸)", min_value=0.0, value=1000.0)
        in_c = st.number_input("投入含碳率(0~1)", value=0.04, format="%.4f")
        out_w = st.number_input("產出產品重(公噸)", min_value=0.0, value=980.0)
        out_c = st.number_input("產出含碳率(0~1)", value=0.005, format="%.4f")
        if st.button("加入質量平衡排放"):
            ton = engine.calc_mass_balance(in_w, in_c, out_w, out_c)
            save_row(
                year,
                proc,
                "範疇一",
                "質量平衡製程",
                proc,
                f"投入{in_w}t/產出{out_w}t",
                ton,
            )
            st.success(f"已加入質量平衡：{ton} 公噸")

    elif ind == "金融保險業":
        inv = st.text_input("被投資企業", value="XX科技")
        amt = st.number_input("投融資餘額(萬元)", min_value=0.0, value=50000.0)
        evic = st.number_input("企業總價值EVIC(萬元)", min_value=1.0, value=500000.0)
        co2 = st.number_input("企業範疇1+2碳排(公噸)", min_value=0.0, value=12000.0)
        if st.button("加入PCAF投融資排放"):
            ton = engine.calc_pcaf(amt, evic, co2)
            save_row(
                year,
                inv,
                "範疇三",
                "PCAF投融資",
                inv,
                f"比例{round((amt/evic)*100,2)}%",
                ton,
            )
            st.success(f"已加入投融資碳排：{ton} 公噸")
    else:
        st.write(
            "服務、航運與零售業請直接使用第一個分頁進行多據點電力、冷媒與車隊填報。"
        )


def tab_summary(comp: str, year: int):
    st.subheader(f"{comp} ({year}年度) 碳盤查清冊")
    if not st.session_state.records:
        st.warning("目前尚無數據，請先至前兩個分頁新增紀錄。")
        return
    df = pd.DataFrame(st.session_state.records)
    tot = df["排放量(公噸CO2e)"].sum()
    s1 = df[df["範疇"] == "範疇一"]["排放量(公噸CO2e)"].sum()
    s2 = df[df["範疇"] == "範疇二"]["排放量(公噸CO2e)"].sum()
    s3 = df[df["範疇"] == "範疇三"]["排放量(公噸CO2e)"].sum()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("總碳排(公噸)", f"{tot:,.4f}")
    k2.metric("範疇一", f"{s1:,.4f}")
    k3.metric("範疇二", f"{s2:,.4f}")
    k4.metric("範疇三", f"{s3:,.4f}")

    st.dataframe(df, use_container_width=True)
    st.bar_chart(df.groupby("排放類別")["排放量(公噸CO2e)"].sum())

    csv = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "下載碳盤查清冊 (CSV)",
        csv,
        f"{comp}_{year}_碳盤查清冊.csv",
        "text/csv",
    )


def main():
    st.set_page_config(page_title="上市櫃公司全行業碳盤查系統", layout="wide")
    if "records" not in st.session_state:
        st.session_state.records = []

    st.title("上市櫃公司全行業溫室氣體碳盤查平台")
    with st.sidebar:
        comp = st.text_input("公司名稱", value="範例科技股份有限公司")
        year = st.selectbox("盤查年度", [2025, 2024, 2023])
        ind = st.selectbox(
            "產業分類",
            [
                "半導體與光電電子業",
                "傳統製造業",
                "金融保險業",
                "一般服務與零售業",
            ],
        )
        if st.button("清空所有紀錄"):
            st.session_state.records = []
            st.rerun()

    engine = CarbonCalculator(year)
    t1, t2, t3 = st.tabs(["1. 通用排放源", "2. 產業專屬模組", "3. 清冊總覽與匯出"])
    with t1:
        tab_general(engine, year)
    with t2:
        tab_industry(engine, year, ind)
    with t3:
        tab_summary(comp, year)


if __name__ == "__main__":
    main()
