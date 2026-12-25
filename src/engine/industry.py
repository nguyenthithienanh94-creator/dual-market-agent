"""Industry Intelligence Engine — Sector-first analysis grounded in Macro Regime & News.

Evaluates 12 core industries before drilling into individual stocks:
Ngân hàng, Chứng khoán, Bất động sản, Thép, Công nghệ, Bán lẻ, Điện,
Dầu khí, Hàng hóa, Y tế, Tiêu dùng, Vận tải & Cảng biển, and ETF.
"""

from __future__ import annotations

from typing import Any, Optional

from src.engine.macro import MacroSnapshot

INDUSTRY_PROFILES: dict[str, dict[str, Any]] = {
    "Ngân hàng": {
        "cycle_stage": "Tăng trưởng ổn định theo tín dụng",
        "macro_sensitivity": {"rates": "trung tính-tích cực", "gdp": "cao", "fx": "trung bình"},
        "drivers": ["Tăng trưởng tín dụng toàn ngành & biên lãi ròng (NIM).", "Chất lượng tài sản (tỷ lệ nợ xấu NPL & bao phủ nợ xấu)."],
        "risks": ["Áp lực trích lập dự phòng nếu BĐS phục hồi chậm.", "Cạnh tranh lãi suất cho vay làm thu hẹp NIM."],
    },
    "Chứng khoán": {
        "cycle_stage": "Nhạy cảm trực tiếp theo thanh khoản thị trường",
        "macro_sensitivity": {"rates": "cao", "gdp": "trung bình", "fx": "trung bình"},
        "drivers": ["Thanh khoản giao dịch khớp lệnh và dư nợ cho vay margin.", "Kỳ vọng nâng hạng thị trường và dòng vốn ngoại."],
        "risks": ["Biến động mạnh (Beta cao) khi Market Regime chuyển sang Risk-Off.", "Rủi ro danh mục tự doanh."],
    },
    "Bất động sản": {
        "cycle_stage": "Phục hồi phân hóa theo pháp lý & dòng tiền",
        "macro_sensitivity": {"rates": "rất cao", "gdp": "cao", "fx": "thấp"},
        "drivers": ["Mặt bằng lãi suất cho vay mua nhà thấp và tháo gỡ pháp lý dự án.", "Vốn FDI chảy mạnh hỗ trợ nhóm BĐS Khu công nghiệp."],
        "risks": ["Áp lực đáo hạn trái phiếu và đòn bẩy nợ vay cao.", "Tồn kho dự án chậm luân chuyển."],
    },
    "Thép": {
        "cycle_stage": "Chu kỳ hàng hóa & đầu tư công",
        "macro_sensitivity": {"rates": "trung bình", "gdp": "cao", "fx": "trung bình"},
        "drivers": ["Giải ngân đầu tư công, xây dựng dân dụng và giá HRC thế giới.", "Biên lợi nhuận gộp cải thiện khi giá nguyên liệu đầu vào ổn định."],
        "risks": ["Thép giá rẻ nhập khẩu cạnh tranh & rủi ro phòng vệ thương mại.", "Chu kỳ hàng tồn kho biến động mạnh."],
    },
    "Công nghệ": {
        "cycle_stage": "Tăng trưởng cấu trúc (AI, Cloud, Chuyển đổi số)",
        "macro_sensitivity": {"rates": "cao (định giá)", "gdp": "trung bình", "fx": "tích cực khi USD mạnh (xuất khẩu phần mềm)"},
        "drivers": ["Nhu cầu chi tiêu CNTT toàn cầu, AI và hạ tầng trung tâm dữ liệu.", "Doanh thu định kỳ và biên lợi nhuận cao."],
        "risks": ["Định giá P/E cao dễ rung lắc khi lợi suất US10Y tăng mạnh.", "Tốc độ tăng trưởng đơn hàng chậm lại."],
    },
    "Bán lẻ": {
        "cycle_stage": "Phục hồi theo sức mua tiêu dùng nội địa",
        "macro_sensitivity": {"rates": "trung bình", "gdp": "rất cao", "fx": "trung bình"},
        "drivers": ["Tổng mức bán lẻ hàng hóa tăng trưởng và thu nhập khả dụng cải thiện.", "Tối ưu hóa điểm bán & chuỗi bách hóa/nhà thuốc."],
        "risks": ["Biên lợi nhuận ròng mỏng và cạnh tranh giá gay gắt.", "Hàng tồn kho chậm vòng quay."],
    },
    "Điện": {
        "cycle_stage": "Phòng thủ & hưởng lợi từ nhu cầu phụ tải tăng",
        "macro_sensitivity": {"rates": "cao (nợ vay dự án)", "gdp": "trung bình", "fx": "cao (nợ ngoại tệ)"},
        "drivers": ["Tăng trưởng tiêu thụ điện quốc gia theo sản xuất công nghiệp (IIP).", "Dòng tiền cổ tức đều đặn."],
        "risks": ["Rủi ro thủy văn (El Niño / La Niña) và giá khí đầu vào.", "Rủi ro tỷ giá với các nhà máy vay nợ ngoại tệ."],
    },
    "Dầu khí": {
        "cycle_stage": "Chu kỳ theo giá dầu WTI/Brent & dự án thượng nguồn",
        "macro_sensitivity": {"rates": "thấp", "gdp": "trung bình", "fx": "tích cực"},
        "drivers": ["Mặt bằng giá dầu thế giới và tiến độ triển khai dự án khí/điện lớn (như Lô B).", "Nhu cầu vận tải và lọc hóa dầu."],
        "risks": ["Giá dầu đảo chiều mạnh theo quyết định OPEC+ hoặc địa chính trị.", "Biên lọc dầu (crack spread) thu hẹp."],
    },
    "Hàng hóa": {
        "cycle_stage": "Chu kỳ giá hàng hóa quốc tế (Hóa chất, Phân bón, Cao su)",
        "macro_sensitivity": {"rates": "thấp", "gdp": "cao", "fx": "tích cực (xuất khẩu)"},
        "drivers": ["Giá phốt pho, phân bón, cao su và đồng phục hồi theo sản xuất toàn cầu.", "Nhu cầu chất bán dẫn và nông nghiệp."],
        "risks": ["Biến động giá bán đầu ra khó dự báo và chi phí vận tải biển."],
    },
    "Y tế": {
        "cycle_stage": "Phòng thủ dài hạn, ít nhạy cảm với chu kỳ kinh tế",
        "macro_sensitivity": {"rates": "thấp", "gdp": "thấp", "fx": "trung bình"},
        "drivers": ["Già hóa dân số và chi tiêu chăm sóc sức khỏe tăng đều.", "Kênh đấu thầu bệnh viện (ETC) và nhà thuốc hiện đại."],
        "risks": ["Thanh khoản cổ phiếu trên sàn thường thấp hơn nhóm vốn hóa lớn."],
    },
    "Tiêu dùng": {
        "cycle_stage": "Phòng thủ ổn định + xuất khẩu nông/thủy sản",
        "macro_sensitivity": {"rates": "thấp", "gdp": "trung bình", "fx": "phân hóa"},
        "drivers": ["Thương hiệu đầu ngành, dòng tiền tự do ổn định và cổ tức tiền mặt.", "Đơn hàng xuất khẩu sang Mỹ/EU phục hồi."],
        "risks": ["Giá nguyên liệu đầu vào tăng làm co hẹp biên lợi nhuận gộp."],
    },
    "Vận tải & Cảng biển": {
        "cycle_stage": "Gắn liền với kim ngạch Xuất nhập khẩu & Logistics",
        "macro_sensitivity": {"rates": "trung bình", "gdp": "cao", "fx": "tích cực"},
        "drivers": ["Tăng trưởng xuất nhập khẩu và lưu lượng hàng container qua cảng.", "Giá cước vận tải biển và du lịch hàng không."],
        "risks": ["Dư cung đội tàu toàn cầu hoặc rủi ro thuế quan thương mại."],
    },
    "ETF": {
        "cycle_stage": "Phân bổ cốt lõi đa dạng hóa theo chỉ số thị trường",
        "macro_sensitivity": {"rates": "theo thị trường chung", "gdp": "theo thị trường chung", "fx": "theo thị trường"},
        "drivers": ["Chi phí quản lý (Expense Ratio) thấp và tự động tái cân bằng theo rổ chỉ số.", "Giảm thiểu rủi ro đơn lẻ doanh nghiệp."],
        "risks": ["Tập trung tỷ trọng lớn vào nhóm vốn hóa dẫn dắt (vd: Big Tech trong QQQ)."],
    },
}


def build_industry_dashboard(
    macro: MacroSnapshot,
    universe_records: list[dict[str, Any]],
    news_articles: Optional[list[dict[str, Any]]] = None,
    scored_rows: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    """Produce sector-first intelligence combining Macro Regime, News, and Universe."""
    by_sector_uni: dict[str, list[dict[str, Any]]] = {}
    for rec in universe_records:
        sec = rec.get("sector") or "General"
        by_sector_uni.setdefault(sec, []).append(rec)

    scored_by_sym = {r["symbol"]: r for r in (scored_rows or [])}
    news_list = news_articles or []

    us10y = next((g.value for g in macro.global_indicators if g.key == "US10Y"), None)
    oil = next((g.value for g in macro.global_indicators if g.key == "OIL"), None)
    pmi = next((v.value for v in macro.vn_indicators if v.key == "pmi"), None)

    dashboards: list[dict[str, Any]] = []
    for sector_name, profile in INDUSTRY_PROFILES.items():
        uni_list = by_sector_uni.get(sector_name, [])
        sec_news = [n for n in news_list if sector_name in n.get("affected_sectors", [])]
        pos_news = sum(1 for n in sec_news if n.get("sentiment") == "positive")
        neg_news = sum(1 for n in sec_news if n.get("sentiment") == "negative")

        # Deterministic macro outlook score for the sector
        outlook_score = 0
        if macro.regime == "Risk-On":
            outlook_score += 1
        elif macro.regime == "Risk-Off":
            outlook_score -= 1

        if sector_name in {"Bất động sản", "Chứng khoán", "Công nghệ"} and us10y is not None and us10y > 4.6:
            outlook_score -= 1
        if sector_name in {"Thép", "Vận tải & Cảng biển", "Bán lẻ"} and pmi is not None and pmi >= 50.0:
            outlook_score += 1
        if sector_name == "Dầu khí" and oil is not None and oil >= 75.0:
            outlook_score += 1
        if sector_name in {"Y tế", "Điện", "Tiêu dùng"} and macro.regime == "Risk-Off":
            outlook_score += 1  # Defensive shelter
        if pos_news > neg_news:
            outlook_score += 1
        elif neg_news > pos_news:
            outlook_score -= 1

        if outlook_score >= 2:
            outlook = "Thuận lợi (Lợi thế vĩ mô)"
        elif outlook_score <= -1:
            outlook = "Chịu áp lực / Thận trọng"
        else:
            outlook = "Trung tính / Chọn lọc"

        # Aggregate valuation & flow from any scored symbols in this sector
        sec_scored = [
            scored_by_sym[u["symbol"]]
            for u in uni_list
            if u["symbol"] in scored_by_sym
        ]
        pe_vals = [r["pe_ratio"] for r in sec_scored if r.get("pe_ratio") and r["pe_ratio"] > 0]
        avg_pe = round(sum(pe_vals) / len(pe_vals), 1) if pe_vals else None
        avg_score = (
            round(sum(r["total_score"] for r in sec_scored) / len(sec_scored), 1)
            if sec_scored
            else None
        )

        notable = [u["symbol"] for u in uni_list[:8]]

        dashboards.append(
            {
                "sector": sector_name,
                "outlook": outlook,
                "outlook_score": outlook_score,
                "cycle_stage": profile["cycle_stage"],
                "drivers": profile["drivers"],
                "risks": profile["risks"],
                "universe_count": len(uni_list),
                "notable_symbols": notable,
                "avg_pe_observed": avg_pe,
                "avg_research_score": avg_score,
                "news_count": len(sec_news),
                "news_sentiment": f"+{pos_news} / -{neg_news}",
            }
        )

    dashboards.sort(key=lambda x: (x["outlook_score"], x["universe_count"]), reverse=True)
    return dashboards
