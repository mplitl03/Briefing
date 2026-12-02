import os
import json
import sqlite3
import urllib.request
import urllib.parse
from datetime import datetime
import streamlit as st
import pandas as pd
import folium
from folium.plugins import MarkerCluster
from streamlit_folium import st_folium

# ----------------------------------------------------
# 1. 페이지 설정 및 모바일 다크 테마 스타일
# ----------------------------------------------------
st.set_page_config(
    page_title="전국 맛집 지도 · 접대 & 외식",
    page_icon="🍽️",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    @import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css');
    html, body, [class*="css"] {
        font-family: 'Pretendard', -apple-system, BlinkMacSystemFont, system-ui, Roboto, sans-serif;
    }
    .main-title {
        font-size: 1.6rem;
        font-weight: 800;
        margin-bottom: 0.2rem;
        color: #f8fafc;
    }
    .sub-title {
        font-size: 0.9rem;
        color: #94a3b8;
        margin-bottom: 1rem;
    }
    .badge {
        display: inline-block;
        padding: 0.2rem 0.55rem;
        font-size: 0.75rem;
        font-weight: 600;
        border-radius: 9999px;
        margin-right: 0.3rem;
        margin-bottom: 0.3rem;
    }
    .badge-law { background-color: #1e3a8a; color: #93c5fd; border: 1px solid #3b82f6; }
    .badge-michelin { background-color: #831843; color: #fbcfe8; border: 1px solid #ec4899; }
    .badge-lx { background-color: #064e3b; color: #a7f3d0; border: 1px solid #10b981; }
    .badge-old { background-color: #713f12; color: #fde68a; border: 1px solid #f59e0b; }
    .badge-visited { background-color: #14532d; color: #86efac; border: 1px solid #22c55e; }
    .badge-kakao-live { background-color: #78350f; color: #fef08a; border: 1px solid #eab308; }
    .nav-btn {
        display: inline-block;
        text-decoration: none;
        padding: 0.45rem 0.85rem;
        border-radius: 8px;
        font-size: 0.85rem;
        font-weight: 700;
        margin-right: 0.4rem;
        margin-top: 0.4rem;
        text-align: center;
    }
    .nav-btn-kakao { background-color: #fee500; color: #191919 !important; border: 1px solid #fada0a; }
    .nav-btn-naver { background-color: #03c75a; color: #ffffff !important; border: 1px solid #02b150; }
    .restaurant-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 1rem;
        margin-bottom: 0.8rem;
    }
</style>
""", unsafe_allow_html=True)

# ----------------------------------------------------
# 2. 데이터베이스 & 로컬 스토리지 (방문 체크 / 메모 / 사용자 추가 식당)
# ----------------------------------------------------
DB_PATH = os.path.join(os.path.dirname(__file__), "data", "user_visits.db")

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS visits (
            id TEXT PRIMARY KEY,
            visited INTEGER DEFAULT 0,
            rating INTEGER DEFAULT 0,
            note TEXT,
            updated_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS custom_places (
            id TEXT PRIMARY KEY,
            name TEXT,
            address TEXT,
            menu TEXT,
            lat REAL,
            lng REAL,
            category TEXT,
            phone TEXT,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()

def get_all_visits():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("SELECT id, visited, rating, note, updated_at FROM visits", conn)
    conn.close()
    if df.empty:
        return {}
    res = {}
    for _, row in df.iterrows():
        res[row["id"]] = {
            "visited": bool(row["visited"]),
            "rating": int(row["rating"]) if pd.notna(row["rating"]) else 0,
            "note": str(row["note"]) if pd.notna(row["note"]) else "",
            "updated_at": str(row["updated_at"]) if pd.notna(row["updated_at"]) else ""
        }
    return res

def get_custom_places():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("SELECT id, name, address, menu, lat, lng, category, phone FROM custom_places", conn)
    conn.close()
    if df.empty:
        return []
    records = []
    for _, r in df.iterrows():
        records.append({
            "id": r["id"],
            "name": r["name"],
            "address": r["address"],
            "menu": r["menu"],
            "lat": float(r["lat"]) if pd.notna(r["lat"]) else None,
            "lng": float(r["lng"]) if pd.notna(r["lng"]) else None,
            "category": r["category"],
            "phone": r["phone"] if pd.notna(r["phone"]) else "",
            "region": "기타/등록",
            "district": "",
            "sources": ["내가 직접 등록한 식당"],
            "source_count": 1,
            "media": [],
            "media_count": 0,
            "visit_frequency": 0
        })
    return records

def save_visit_record(rest_id, visited, rating, note, custom_place_data=None):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("""
        INSERT INTO visits (id, visited, rating, note, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            visited = excluded.visited,
            rating = excluded.rating,
            note = excluded.note,
            updated_at = excluded.updated_at
    """, (rest_id, 1 if visited else 0, rating, note, now_str))
    
    if custom_place_data:
        c.execute("""
            INSERT INTO custom_places (id, name, address, menu, lat, lng, category, phone, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                address = excluded.address,
                menu = excluded.menu,
                lat = excluded.lat,
                lng = excluded.lng,
                category = excluded.category,
                phone = excluded.phone
        """, (
            rest_id,
            custom_place_data.get("name", ""),
            custom_place_data.get("address", ""),
            custom_place_data.get("menu", ""),
            custom_place_data.get("lat"),
            custom_place_data.get("lng"),
            custom_place_data.get("category", ""),
            custom_place_data.get("phone", ""),
            now_str
        ))
        
    conn.commit()
    conn.close()

# ----------------------------------------------------
# 3. 실시간 카카오 장소 검색 (DB 외 식당 검색 지원)
# ----------------------------------------------------
@st.cache_data(ttl=3600)
def search_kakao_live_places(query):
    if not query or len(query.strip()) < 2:
        return []
    encoded = urllib.parse.quote(query.strip())
    url = f"https://search.map.kakao.com/mapsearch/map.daum?q={encoded}&msFlag=A&sort=0"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15",
        "Referer": "https://m.map.kakao.com/"
    })
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            res = json.loads(r.read().decode())
            places = res.get("place", [])
            results = []
            for p in places[:12]:
                cid = p.get("confirmid")
                cname = p.get("last_cate_name") or p.get("cate_name_depth2") or "음식점"
                p_name = p.get("name") or "식당"
                p_addr = p.get("new_address") or p.get("address") or ""
                p_lat = float(p.get("lat")) if p.get("lat") else None
                p_lng = float(p.get("lon")) if p.get("lon") else None
                if not p_lat or not p_lng:
                    continue
                results.append({
                    "id": f"K_{cid}",
                    "name": p_name,
                    "address": p_addr,
                    "lat": p_lat,
                    "lng": p_lng,
                    "category": cname,
                    "menu": cname,
                    "rating": float(p.get("rating_average") or 0),
                    "phone": p.get("tel") or "",
                    "sources": ["카카오 실시간 검색"],
                    "source_count": 1,
                    "media": [],
                    "media_count": 0,
                    "visit_frequency": 0,
                    "is_live_result": True
                })
            return results
    except Exception:
        return []

# ----------------------------------------------------
# 4. 마스터 맛집 데이터 로드
# ----------------------------------------------------
@st.cache_data
def load_matzip_data():
    json_path = os.path.join(os.path.dirname(__file__), "data", "korea_matzip_master.json")
    if not os.path.exists(json_path):
        json_path = os.path.join(os.path.dirname(__file__), "..", "downloads", "korea_matzip_master.json")
    with open(json_path, "r", encoding="utf-8") as f:
        records = json.load(f)
    return records

base_records = load_matzip_data()
custom_records = get_custom_places()
all_records = custom_records + base_records
visits_map = get_all_visits()

# ----------------------------------------------------
# 5. 사이드바 - 검색 및 필터 컨트롤
# ----------------------------------------------------
st.sidebar.markdown("### 🔍 맛집 필터")

search_kw = st.sidebar.text_input("식당명 · 메뉴 · 동/구 검색", placeholder="예: 부영보신탕, 한우, 여의도, 설렁탕")

# 권역 목록 추출
regions = ["전체"] + sorted(list(set(r.get("region") for r in base_records if r.get("region") and r.get("region") != "해외")))
selected_region = st.sidebar.selectbox("📍 권역 선택", regions, index=0)

# 시군구 목록
if selected_region != "전체":
    districts = ["전체"] + sorted(list(set(r.get("district") for r in base_records if r.get("region") == selected_region and r.get("district"))))
    selected_district = st.sidebar.selectbox(f"{selected_region} 시·군·구", districts, index=0)
else:
    selected_district = "전체"

theme_option = st.sidebar.selectbox(
    "🏷️ 추천 테마 / 출처",
    [
        "전체 보기",
        "🏢 공무원 법카 회식·접대 맛집",
        "🌟 미슐랭 & 블루리본 검증 맛집",
        "📐 국토정보공사(LX) 측량사 200선",
        "📜 30년 이상 백년가게 & 노포",
        "✅ 내가 가본 곳 모아보기"
    ],
    index=0
)

sort_option = st.sidebar.selectbox(
    "🎯 정렬 기준",
    [
        "🌟 검증 매체 수 많은 순",
        "🏢 법카 방문 횟수 순",
        "🔤 상호명 가나다순"
    ],
    index=0
)

# 1차 내부 DB 필터링
filtered = []
for r in all_records:
    r_id = r["id"]
    is_visited = visits_map.get(r_id, {}).get("visited", False)
    
    # 1. 권역 필터
    if selected_region != "전체" and r.get("region") != selected_region and r.get("region") != "기타/등록":
        continue
    if selected_district != "전체" and r.get("district") != selected_district:
        continue
    
    # 2. 테마 필터
    if theme_option == "🏢 공무원 법카 회식·접대 맛집":
        if not r.get("visit_frequency") or r.get("visit_frequency") < 1:
            continue
    elif theme_option == "🌟 미슐랭 & 블루리본 검증 맛집":
        media = r.get("media", [])
        if not any("미쉐린" in m or "블루리본" in m for m in media):
            continue
    elif theme_option == "📐 국토정보공사(LX) 측량사 200선":
        sources = r.get("sources", [])
        if not any("LX" in s for s in sources):
            continue
    elif theme_option == "📜 30년 이상 백년가게 & 노포":
        sources = r.get("sources", [])
        since = r.get("since")
        if not since and not any("30년" in s for s in sources):
            continue
    elif theme_option == "✅ 내가 가본 곳 모아보기":
        if not is_visited:
            continue

    # 3. 검색어 필터
    if search_kw:
        kw = search_kw.strip().lower()
        target = f"{r.get('name','')} {r.get('menu','')} {r.get('category','')} {r.get('address','')} {' '.join(r.get('media',[]))}".lower()
        if kw not in target:
            continue
            
    filtered.append(r)

# 2차: 검색어가 있는데 내부 DB 결과가 적거나 없으면 카카오 실시간 검색 자동 보강
live_places = []
if search_kw and len(search_kw.strip()) >= 2:
    live_places = search_kakao_live_places(search_kw.strip())
    # 내부 DB에 이미 존재하는 상호+주소는 중복 제외
    existing_keys = set((r["name"].replace(" ", ""), (r.get("address") or "")[:10].replace(" ", "")) for r in filtered)
    unique_live = []
    for lp in live_places:
        key = (lp["name"].replace(" ", ""), lp["address"][:10].replace(" ", ""))
        if key not in existing_keys:
            unique_live.append(lp)
    
    if len(filtered) == 0:
        # 내부 DB에 아예 없으면 실시간 검색 결과를 메인으로 채택
        filtered = unique_live
    else:
        # 내부 DB 결과가 있어도 뒤에 실시간 검색 결과 추가 (통합 뷰)
        filtered = filtered + unique_live

# 정렬 적용
if sort_option == "🌟 검증 매체 수 많은 순":
    filtered.sort(key=lambda x: (x.get("media_count") or 0, x.get("source_count") or 0, x.get("visit_frequency") or 0), reverse=True)
elif sort_option == "🏢 법카 방문 횟수 순":
    filtered.sort(key=lambda x: (x.get("visit_frequency") or 0, x.get("media_count") or 0), reverse=True)
elif sort_option == "🔤 상호명 가나다순":
    filtered.sort(key=lambda x: x.get("name", ""))

# ----------------------------------------------------
# 6. 메인 레이아웃 및 헤더
# ----------------------------------------------------
st.markdown("<div class='main-title'>🍽️ 전국 맛집 지도 · 접대 & 외식</div>", unsafe_allow_html=True)

live_note = " (🌐 카카오 전국 실시간 검색 포함)" if (search_kw and len(search_kw.strip()) >= 2) else ""
st.markdown(f"<div class='sub-title'>전국 검증 맛집 <b>{len(base_records):,}곳</b> + 내 등록 맛집 <b>{len(custom_records)}곳</b> 중 조건에 맞는 맛집 <b>{len(filtered):,}곳</b>{live_note}</div>", unsafe_allow_html=True)

# 3개 탭 구성
tab_map, tab_list, tab_my = st.tabs(["🗺️ 카카오·네비 연동 지도", "📋 맛집 목록 & 상세 카드", "📒 내 방문·접대 기록장"])

# ----------------------------------------------------
# 7. 탭 1: 지도 뷰 (Folium + 카카오맵 길찾기 딥링크)
# ----------------------------------------------------
with tab_map:
    map_lat, map_lng, zoom_start = 37.5665, 126.9780, 12
    valid_coords = [r for r in filtered if r.get("lat") and r.get("lng")]
    
    if valid_coords:
        if selected_region == "경기" and any("수원" in r.get("district","") for r in valid_coords):
            map_lat, map_lng, zoom_start = 37.2636, 127.0286, 12
        elif selected_region in ("대구&경북", "경북"):
            map_lat, map_lng, zoom_start = 36.0190, 129.3435, 10
        elif selected_region != "전체" or search_kw:
            map_lat = sum(r["lat"] for r in valid_coords[:20]) / min(20, len(valid_coords))
            map_lng = sum(r["lng"] for r in valid_coords[:20]) / min(20, len(valid_coords))
            zoom_start = 14 if search_kw else 12
    
    m = folium.Map(
        location=[map_lat, map_lng],
        zoom_start=zoom_start,
        tiles="OpenStreetMap",
        control_scale=True
    )
    
    marker_cluster = MarkerCluster(name="맛집 클러스터").add_to(m)
    
    display_limit = 250
    display_items = valid_coords[:display_limit]
    
    for r in display_items:
        r_id = r["id"]
        name = r.get("name", "식당")
        menu = r.get("menu") or r.get("category") or "음식점"
        addr = r.get("address", "")
        freq = r.get("visit_frequency")
        media = r.get("media", [])
        is_visited = visits_map.get(r_id, {}).get("visited", False)
        is_live = r.get("is_live_result", False)
        
        kakao_navi_url = f"https://map.kakao.com/link/to/{name},{r['lat']},{r['lng']}"
        kakao_map_url = f"https://map.kakao.com/link/map/{name},{r['lat']},{r['lng']}"
        
        badge_html = ""
        if is_live:
            badge_html += "<span style='background:#78350f;color:#fef08a;padding:2px 6px;border-radius:10px;font-size:11px;'>카카오 실시간 검색</span> "
        elif freq and freq >= 1:
            badge_html += f"<span style='background:#1e3a8a;color:#93c5fd;padding:2px 6px;border-radius:10px;font-size:11px;'>법카 {freq}회</span> "
        for m_name in media[:2]:
            badge_html += f"<span style='background:#831843;color:#fbcfe8;padding:2px 6px;border-radius:10px;font-size:11px;'>{m_name}</span> "
        if is_visited:
            badge_html += "<span style='background:#14532d;color:#86efac;padding:2px 6px;border-radius:10px;font-size:11px;'>가본 곳 ✅</span>"

        popup_content = f"""
        <div style='font-family:-apple-system,BlinkMacSystemFont,sans-serif; width:220px; font-size:13px;'>
            <div style='font-weight:800; font-size:15px; margin-bottom:4px; color:#111827;'>{name}</div>
            <div style='margin-bottom:6px;'>{badge_html}</div>
            <div style='color:#4b5563; margin-bottom:3px;'><b>메뉴:</b> {menu}</div>
            <div style='color:#6b7280; font-size:11px; margin-bottom:8px;'>{addr}</div>
            <div style='display:flex; gap:6px;'>
                <a href='{kakao_navi_url}' target='_blank' style='flex:1; background:#fee500; color:#191919; text-decoration:none; padding:6px; border-radius:6px; font-weight:700; font-size:11px; text-align:center;'>🚗 카카오내비</a>
                <a href='{kakao_map_url}' target='_blank' style='flex:1; background:#3b82f6; color:#ffffff; text-decoration:none; padding:6px; border-radius:6px; font-weight:700; font-size:11px; text-align:center;'>🗺️ 카카오맵</a>
            </div>
        </div>
        """
        
        icon_color = "green" if is_visited else ("orange" if is_live else ("red" if freq and freq >= 10 else "blue"))
        folium.Marker(
            location=[r["lat"], r["lng"]],
            popup=folium.Popup(popup_content, max_width=260),
            tooltip=f"{name} ({menu})",
            icon=folium.Icon(color=icon_color, icon="cutlery", prefix="fa")
        ).add_to(marker_cluster)
        
    st_folium(m, width="100%", height=480, returned_objects=[])
    
    if len(valid_coords) > display_limit:
        st.caption(f"💡 지도 반응 속도를 위해 상위 {display_limit}곳의 핀을 먼저 표시했습니다. 상세 목록이나 검색어로 좁혀보실 수 있습니다.")

# ----------------------------------------------------
# 8. 탭 2: 리스트 뷰 및 방문 기록 모달/카드
# ----------------------------------------------------
with tab_list:
    st.markdown(f"#### 📋 맛집 리스트 ({len(filtered):,}곳)")
    
    for r in filtered[:40]:
        r_id = r["id"]
        v_data = visits_map.get(r_id, {})
        is_visited = v_data.get("visited", False)
        current_note = v_data.get("note", "")
        current_rating = v_data.get("rating", 0)
        is_live = r.get("is_live_result", False)
        
        kakao_navi = f"https://map.kakao.com/link/to/{r['name']},{r.get('lat','')},{r.get('lng','')}"
        kakao_map = f"https://map.kakao.com/link/map/{r['name']},{r.get('lat','')},{r.get('lng','')}"
        naver_search = f"https://search.naver.com/search.naver?where=nexearch&query={r['name']}+{r.get('address','')}"
        
        with st.container():
            col_main, col_action = st.columns([3, 1])
            with col_main:
                badges = []
                if is_live:
                    badges.append("<span class='badge badge-kakao-live'>🌐 카카오 실시간 검색</span>")
                if r.get("visit_frequency"):
                    badges.append(f"<span class='badge badge-law'>법카 {r['visit_frequency']}회 집행</span>")
                for med in r.get("media", []):
                    badges.append(f"<span class='badge badge-michelin'>{med}</span>")
                if any("LX" in s for s in r.get("sources", [])):
                    badges.append("<span class='badge badge-lx'>LX 측량사 200선</span>")
                if r.get("since"):
                    badges.append(f"<span class='badge badge-old'>{r['since']}년 창업</span>")
                if is_visited:
                    badges.append("<span class='badge badge-visited'>✅ 가본 곳</span>")
                
                badge_str = " ".join(badges)
                st.markdown(f"### {r['name']} {badge_str}", unsafe_allow_html=True)
                st.write(f"🍲 **대표 메뉴:** {r.get('menu') or r.get('category') or '한식/음식점'}")
                phone_str = f" · 📞 {r['phone']}" if r.get("phone") else ""
                st.write(f"📍 **주소:** {r.get('address')}{phone_str}")
                
                btn_html = f"""
                <a href='{kakao_navi}' target='_blank' class='nav-btn nav-btn-kakao'>🚗 카카오내비 길찾기</a>
                <a href='{kakao_map}' target='_blank' class='nav-btn nav-btn-kakao'>🗺️ 카카오맵 열기</a>
                <a href='{naver_search}' target='_blank' class='nav-btn nav-btn-naver'>네이버 지도 검색</a>
                """
                st.markdown(btn_html, unsafe_allow_html=True)
                
            with col_action:
                with st.expander("📝 방문·접대 기록", expanded=is_visited):
                    new_visited = st.checkbox("가본 곳 체크", value=is_visited, key=f"v_{r_id}")
                    new_rating = st.slider("내 평점", 1, 5, value=current_rating if current_rating > 0 else 4, key=f"r_{r_id}")
                    new_note = st.text_area("접대 메모 / 룸 / 추천메뉴", value=current_note, placeholder="예: 4인 룸 예약 필수, 갈비탕 추천", key=f"n_{r_id}", height=80)
                    if st.button("저장", key=f"save_{r_id}"):
                        custom_data = r if is_live else None
                        save_visit_record(r_id, new_visited, new_rating, new_note, custom_place_data=custom_data)
                        st.success("저장 완료!")
                        st.rerun()
            st.markdown("---")

# ----------------------------------------------------
# 9. 탭 3: 내 방문·접대 기록장
# ----------------------------------------------------
with tab_my:
    visited_ids = [rid for rid, v in visits_map.items() if v.get("visited")]
    st.markdown(f"#### 📒 내가 가본 식당 & 접대 기록장 ({len(visited_ids)}곳)")
    
    if not visited_ids:
        st.info("아직 '가본 곳'으로 체크된 식당이 없습니다. 리스트에서 [가본 곳 체크]를 누르고 메모를 남겨보세요! (실시간 검색한 식당도 저장하면 영구 등록됩니다.)")
    else:
        visited_records = []
        for r in all_records:
            if r["id"] in visited_ids:
                v_info = visits_map[r["id"]]
                visited_records.append({
                    "상호명": r["name"],
                    "지역": f"{r.get('region','')} {r.get('district','')}".strip(),
                    "대표메뉴": r.get("menu") or r.get("category"),
                    "내 평점": f"{'⭐' * v_info.get('rating', 0)}",
                    "접대 메모": v_info.get("note", ""),
                    "주소": r.get("address", ""),
                    "기록일": v_info.get("updated_at", "")
                })
        
        df_my = pd.DataFrame(visited_records)
        st.dataframe(df_my, use_container_width=True)
        
        csv_data = df_my.to_csv(index=False).encode('utf-8-sig')
        st.download_button("📥 내 맛집 기록 엑셀(CSV) 다운로드", csv_data, "my_matzip_records.csv", "text/csv")
