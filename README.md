# Dual-Market Watchlist Agent v3 — AI Stock Research Terminal

**Dual-Market Watchlist Agent v3** là nền tảng trợ lý nghiên cứu chứng khoán (**Watchlist & Research Copilot**) cho thị trường **Việt Nam** (HOSE/HNX/UPCOM — `VND`) và **Quốc tế / ETF** (US — `USD`) gồm đầy đủ **7 khu vực chuyên sâu**: Market Overview, Stock Screener, Deep Analysis (biểu đồ nến đa khung + 8 indicator), Macro Intelligence, Watchlist & Portfolio Simulator, Daily Opportunity Radar (6 nhóm) và AI Copilot (3 chế độ: Research / Beginner / Challenge).

> **Lưu ý quan trọng:** Đây **không phải** công cụ dự đoán giá hay tự động ra lệnh Mua/Bán. Toàn bộ chỉ số, điểm số (0–100) và cờ đỏ (red flags) đều được tính toán **thuần bằng code Python** (`src/engine/`). Lớp LLM (`src/agent/`) **chỉ** đọc dữ liệu JSON đã tính sẵn để viết nhận định, phản biện và điều kiện sai (*invalidation trigger*).

---

## 1. Cấu trúc thư mục chính (v3)

```text
dual-market-agent/
├── .streamlit/config.toml      # Giao diện Dark Fintech Terminal mặc định cho Streamlit Cloud
├── config/
│   ├── watchlist.json          # Danh sách mã theo dõi, tách riêng markets.VN (VND) và markets.INTL (USD)
│   ├── scoring_weights.json    # Trọng số 0–100 tách riêng stock/etf, ngưỡng cờ đỏ và luật hạ độ tin cậy
│   ├── macro_snapshot.json     # Chỉ số vĩ mô VN & Toàn cầu kèm ngày cập nhật & data_status
│   └── glossary.json           # Từ điển thuật ngữ tài chính + ví dụ cho người mới (Learning Center)
├── data/
│   ├── raw/                    # Cache JSON theo ngày từ live connector (TTL mặc định 1 ngày, bị gitignore)
│   ├── processed/              # Dữ liệu sau xử lý (bị gitignore)
│   └── app.db                  # SQLite cục bộ lưu lịch sử điểm, ghi chú, bộ lọc, cảnh báo, danh mục giả lập
├── src/
│   ├── models.py               # Schema Pydantic v2 (AssetSnapshot, ScoredAssetMemo, DataQuality, ResearchNarrative)
│   ├── connectors/             # Tải dữ liệu (mock, yfinance INTL, adapter VN, cache JSON, loader, watchlist CRUD)
│   ├── engine/                 # Tính điểm, kỹ thuật (MA20/50/200, BB, RSI, MACD), vĩ mô, screener, radar, portfolio
│   ├── agent/                  # Research Narrative & AI Copilot 3 chế độ (Research / Beginner / Challenge)
│   ├── storage/                # Lưu/đọc SQLite (lịch sử điểm, ghi chú, preset lọc, cảnh báo giá, danh mục giả lập)
│   ├── api/                    # FastAPI REST API v3 (phục vụ bản React Terminal)
│   └── ui/                     # Full v3 Fintech Terminal trên Streamlit (tự động deploy trên Streamlit Cloud)
├── frontend/                   # Bản giao diện React + TypeScript + Tailwind + TradingView Lightweight Charts
├── scripts/run_v3.py           # Khởi chạy bản FastAPI + React bằng 1 lệnh
├── tests/                      # 32 unit tests pytest (offline 100%)
└── README.md
```

---

## 2. Hướng dẫn cài đặt & chạy local

### Bước 1: Clone repository
```bash
git clone https://github.com/nguyenthithienanh94-creator/dual-market-agent.git
cd dual-market-agent
```

### Bước 2: Tạo và kích hoạt môi trường ảo (`venv`)
**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### Bước 3: Cài đặt thư viện
```bash
pip install -r requirements.txt
```

### Bước 4: Tạo file cấu hình `.env`
**macOS / Linux:**
```bash
cp .env.example .env
```

**Windows (PowerShell):**
```powershell
copy .env.example .env
```

> **Bảo mật & Git:** Không commit file `.env`, `data/app.db`, `__pycache__/` hoặc các file cache runtime trong `data/raw/`. Tất cả đã được cấu hình bỏ qua trong `.gitignore`.

### Bước 5: Chạy kiểm thử (`pytest`)
```bash
pytest -v
```

### Bước 6: Khởi chạy giao diện **v3 Fintech Terminal (Khuyên dùng)**

**Lần đầu build giao diện React (cần Node.js 18+):**
```bash
cd frontend
npm install
npm run build
cd ..
```

**Chạy ứng dụng bằng 1 lệnh duy nhất (Windows / macOS / Linux):**
```bash
python scripts/run_v3.py
```
Mở trình duyệt tại `http://127.0.0.1:8000` (FastAPI tự phục vụ cả REST API `/api/v1/*` lẫn giao diện React Terminal 7 trang: Market Overview, Stock Screener, Deep Analysis với biểu đồ TradingView, Macro Intelligence, Watchlist & Portfolio Simulator, Daily Opportunity Radar và AI Copilot 3 chế độ).

*(Dự phòng — giao diện Streamlit v2 cũ vẫn giữ nguyên hoạt động song song: `streamlit run src/ui/app.py`.)*

---

## 3. Giải thích các chế độ cấu hình trong `.env`

| Biến môi trường | Giá trị hỗ trợ | Ý nghĩa |
|---|---|---|
| `DATA_MODE` | `mock` / `live` / `auto` | - **`mock`**: Dùng dữ liệu mẫu offline để kiểm thử nhanh, không cần mạng.<br>- **`live`**: Gọi dữ liệu thật qua connector và lưu cache JSON theo ngày vào `data/raw/` (TTL mặc định `1` ngày để tránh gọi API lặp lại và hạn chế rate limit).<br>- **`auto`**: Ưu tiên đọc cache còn hạn / gọi dữ liệu live; nếu lỗi mạng, rate limit hoặc thiếu dữ liệu cho mã nào thì tự động fallback về `mock` của đúng mã đó kèm ghi chú nguồn. |
| `LLM_PROVIDER` | `mock` / `gemini` / `openai` | - **`mock`**: Chế độ fallback rule-based viết nhận định tiếng Việt từ JSON đã tính sẵn, không cần API key.<br>- **`gemini`**: Gọi Google Gemini (`GEMINI_API_KEY`, `GEMINI_MODEL`).<br>- **`openai`**: Gọi OpenAI (`OPENAI_API_KEY`, `OPENAI_MODEL`).<br>*(Nếu thiếu API key hoặc gọi API lỗi, hệ thống tự fallback về rule-based.)* |
| `DB_PATH` | Đường dẫn file (mặc định `data/app.db`) | Đường dẫn cơ sở dữ liệu SQLite cục bộ lưu lịch sử điểm số theo ngày (`score_history`) và ghi chú cá nhân cho từng mã (`user_notes`). |
| `USD_VND_DISPLAY_RATE` | Số thực (mặc định `25400`) | Tỷ giá quy đổi tham chiếu **chỉ dùng ở lớp hiển thị UI**. |

---

## 4. Tách biệt tiền tệ & lưu ý tỷ giá (`USD_VND_DISPLAY_RATE`)

- Schema [`AssetSnapshot`](src/models.py) khóa chặt quy tắc:
  - Thị trường **VN** chỉ dùng tiền tệ `VND` và sàn `HOSE`, `HNX`, `UPCOM`.
  - Thị trường **INTL** chỉ dùng tiền tệ `USD` và sàn quốc tế (`NYSE`, `NASDAQ`, `AMEX`, `ETF_US`, `OTHER`).
- **Engine tính điểm (`src/engine/`) không trộn lẫn `VND` và `USD`.** Các chỉ số định giá, thanh khoản và ngưỡng cờ đỏ luôn được đánh giá trong đơn vị tiền tệ gốc của từng thị trường.
- Biến `USD_VND_DISPLAY_RATE` **chỉ phục vụ quy đổi tham chiếu ở lớp hiển thị UI** giúp người dùng dễ hình dung giá tương đương — **không phải** tỷ giá khớp lệnh hay tỷ giá tài chính chính thức.

---

## 5. Độ tin cậy dữ liệu (`DataQuality`)

Hệ thống tuân thủ nguyên tắc **không bịa số**:
- Khi nguồn dữ liệu (ví dụ Yahoo Finance với một số mã như `VCB`, `E1VFVN30`) không trả về một trường bắt buộc, giá trị đó được giữ nguyên là `None`.
- Mọi trường bị thiếu được liệt kê rõ trong `data_quality.missing_fields`, kèm tỷ lệ hoàn thiện `completeness_ratio`.
- Hệ thống tự động hạ mức `confidence_level` (`high` → `medium` → `low`) và gắn trạng thái `insufficient_data` nếu dữ liệu không đủ ngưỡng tối thiểu để xếp hạng.
- Trên giao diện Streamlit, mỗi mã đều hiển thị rõ badge nguồn dữ liệu (`mock` / `live` / `cached`) và ngày cập nhật (`as_of_date`).

---

## 6. Miễn trừ trách nhiệm (Disclaimer)

Toàn bộ điểm số (0–100), trạng thái nghiên cứu (`strong_watchlist`, `monitor`, `caution`, `insufficient_data`), cờ đỏ và phần nhận định trong **Dual-Market Watchlist Agent** chỉ phục vụ mục đích **nghiên cứu, học tập và tổ chức danh sách theo dõi cá nhân**. Nội dung này **không phải** khuyến nghị đầu tư tài chính, không kêu gọi Mua/Bán và không đảm bảo kết quả giao dịch trong tương lai.
