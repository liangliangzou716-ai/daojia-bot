"""Daojia backend API wrapper.

All operations use the validated patterns from test scripts and SKILL.md.
Session cookies are injected per-user for correct creator attribution.
"""
import re
import requests
from bs4 import BeautifulSoup

BASE_URL = "https://adm1n.daojia.com.au"
UA = "Mozilla/5.0 (DaojiaBot/1.0)"


def make_session(cookies: dict) -> requests.Session:
    """Create a requests.Session with the given cookies."""
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    for k, v in cookies.items():
        s.cookies.set(k, v, domain="adm1n.daojia.com.au")
    return s


def ajax_headers(referer: str) -> dict:
    return {
        "Referer": referer,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }


# ─── Login ────────────────────────────────────────────────────────

def login_step1(session: requests.Session) -> dict:
    """GET login page, return the ci_session cookie value."""
    r = session.get(f"{BASE_URL}/login/index")
    return {"status": "ok"}


def login_step2(session: requests.Session, email: str, password: str) -> dict:
    """POST credentials, check if 2FA is required."""
    r = session.post(
        f"{BASE_URL}/login/check",
        data={
            "data[email]": email,
            "data[password]": password,
        },
        headers={
            **ajax_headers(f"{BASE_URL}/login/index"),
            "Accept": "application/json",
        },
    )
    return r.json()


def login_2fa(session: requests.Session, email: str, password: str, code: str) -> dict:
    """POST with 2FA code to complete login."""
    r = session.post(
        f"{BASE_URL}/login/check",
        data={
            "data[email]": email,
            "data[password]": password,
            "data[logincode]": code,
        },
        headers={
            **ajax_headers(f"{BASE_URL}/login/index"),
            "Accept": "application/json",
        },
    )
    return r.json()


def get_session_cookies(session: requests.Session) -> dict:
    """Extract cookies from session as a dict."""
    cookies = {}
    for cookie in session.cookies:
        cookies[cookie.name] = cookie.value
    return cookies


# ─── Dictionary Queries ───────────────────────────────────────────

def query_dict(session: requests.Session, dict_id: str) -> list[dict]:
    """Query a dictionary by ID. Returns list of {id, name, relevance}."""
    r = session.post(
        f"{BASE_URL}/dictionary/DictionaryData/getDataByTypeId/{dict_id}",
        headers=ajax_headers(f"{BASE_URL}/move/homeMove/addView"),
    )
    try:
        return r.json()
    except Exception:
        return []


# ─── Moving Orders ────────────────────────────────────────────────

# Known plate numbers (plate_number_id: "N号车-PLATE")
PLATE_NUMBERS = {
    "1号车": "1557298179",   # 小型箱货 DH69FT
    "2号车": "1557298236",   # 小型箱货 DD80XF
    "5号车": "1557298398",   # 小型箱货 DA24WF
    "8号车": "1551404752",   # 面包车 FLV15Q
    "12号车": "1551929883",  # 中型箱货 EQT17P
    "14号车": "1552463319",  # 小型箱货 DD46EP
    "15号车": "1669266459",  # 中型箱货 XO97IA
}

VEHICLE_TYPES = {
    "面包车": "1551345549",
    "小型箱货": "1552463010",
    "中型箱货": "1551345539",
    "大型箱货": "1551686190",
    "特大厢货": "1557383838",
}

VEHICLE_DEFAULTS = {
    "面包车": {"estimated_time": "2", "operates_num": "1"},
    "小型箱货": {"estimated_time": "4", "operates_num": "2"},
    "中型箱货": {"estimated_time": "5", "operates_num": "2"},
    "大型箱货": {"estimated_time": "6", "operates_num": "2"},
    "特大厢货": {"estimated_time": "7", "operates_num": "2"},
}


def create_moving_order(session: requests.Session, params: dict) -> dict:
    """Create a moving (搬家) order. Returns {success, msg, order_number, short_id}."""
    # Step 0: GET addView to init PHP session and get form defaults
    r = session.get(
        f"{BASE_URL}/move/homeMove/addView",
        headers={"Referer": f"{BASE_URL}/move/HomeMove"},
    )
    soup = BeautifulSoup(r.text, "html.parser")
    form = {}
    for inp in soup.find_all("input"):
        n = inp.get("name", "")
        if n:
            form[n] = inp.get("value", "")
    for sel in soup.find_all("select"):
        n = sel.get("name", "")
        if not n:
            continue
        selected = sel.find("option", selected=True)
        form[n] = selected.get("value", "0") if selected else "0"

    # Determine vehicle type
    plate = params.get("plate_number", "")
    vehicle_type = None
    for vtype, vid in VEHICLE_TYPES.items():
        # Quick heuristic: check if this plate is in the known dict
        pass
    # Default to params or derive from plate
    vid = params.get("vehicle_type", "1551345549")
    defaults = VEHICLE_DEFAULTS.get(
        {v: k for k, v in VEHICLE_TYPES.items()}.get(vid, "面包车"),
        VEHICLE_DEFAULTS["面包车"],
    )

    form.update({
        "order_type": params.get("order_type", "1"),
        "member_name": params.get("member_name", ""),
        "member_phone": params.get("member_phone", ""),
        "service_date": params.get("service_date", ""),
        "service_time": params.get("service_time", "08:00:00"),
        "vehicle_type": vid,
        "plate_number": PLATE_NUMBERS.get(plate, params.get("plate_number", "0")),
        "salary_vehicle_type": vid,
        "estimated_time": params.get("estimated_time", defaults["estimated_time"]),
        "operates_num": params.get("operates_num", defaults["operates_num"]),
        "statistical_type": "1",
        "km": params.get("km", "0"),
        "is_verify": "0",
        "is_xhs_wechat": params.get("is_xhs_wechat", "0"),
        "insurance_amount": "0",
        # Move out
        "move_out_street": params.get("move_out_street", ""),
        "move_out_suburb": params.get("move_out_suburb", ""),
        "move_out_state": params.get("move_out_state", "NSW"),
        "move_out_postcode": params.get("move_out_postcode", ""),
        "move_out_floor": params.get("move_out_floor", "1551412462"),
        "move_out_parking": params.get("move_out_parking", "1551410087"),
        "move_out_name": params.get("move_out_name", params.get("member_name", "")),
        "move_out_phone": params.get("move_out_phone", params.get("member_phone", "")),
        # Move in
        "move_in_street": params.get("move_in_street", ""),
        "move_in_suburb": params.get("move_in_suburb", ""),
        "move_in_state": params.get("move_in_state", "NSW"),
        "move_in_postcode": params.get("move_in_postcode", ""),
        "move_in_floor": params.get("move_in_floor", "1551412462"),
        "move_in_parking": params.get("move_in_parking", "1551410087"),
        "move_in_name": params.get("move_in_name", params.get("member_name", "")),
        "move_in_phone": params.get("move_in_phone", params.get("member_phone", "")),
        # Origin/source
        "source": params.get("source", "1566883592"),
        "channel": params.get("channel", "1573873696"),
        "company": params.get("company", "1"),
        "cooperation": "0",
        "wechat": params.get("wechat", ""),
        "driver": "0",
        "worker": "0",
    })

    # Conditional fields
    if form.get("is_xhs_wechat") == "1":
        form.setdefault("xhs_add_date", params.get("xhs_add_date", ""))

    # Remove price fields
    for sk in ["labor_cost", "stairs_cost", "heavy_cost", "other_cost",
               "discount", "paid_amount", "final_amount", "staff_remark"]:
        form.pop(sk, None)

    headers = ajax_headers(f"{BASE_URL}/move/homeMove/addView")

    # Step 1: verify_schedule
    r1 = session.post(f"{BASE_URL}/move/homeMove/verify_schedule",
                      data=form, headers=headers)
    resp1 = r1.json()
    if not resp1.get("success") and "冲突" not in resp1.get("msg", ""):
        return {"success": False, "msg": f"Schedule check failed: {resp1.get('msg')}"}

    # Step 2: worker_verify_schedule
    r2 = session.post(f"{BASE_URL}/move/homeMove/worker_verify_schedule",
                      data=form, headers=headers)
    resp2 = r2.json()
    if not resp2.get("success"):
        return {"success": False, "msg": f"Worker check failed: {resp2.get('msg')}"}

    # Step 3: add
    r3 = session.post(f"{BASE_URL}/move/homeMove/add",
                      data=form, headers=headers)
    resp3 = r3.json()
    if not resp3.get("success"):
        return {"success": False, "msg": f"Create failed: {resp3.get('msg')}"}

    order_number = str(resp3.get("data", ""))
    # Get short ID
    short_id = order_number
    try:
        r4 = session.get(
            f"{BASE_URL}/move/homeMove/homeMoveInfo?order_number={order_number}",
            headers={"Referer": f"{BASE_URL}/move/homeMove/index"},
        )
        m = re.search(r"M\d+", r4.text)
        if m:
            short_id = m.group(0)
    except Exception:
        pass

    return {"success": True, "msg": "创建搬家订单成功",
            "order_number": order_number, "short_id": short_id}


# ─── Pest Control Orders ──────────────────────────────────────────

PEST_DICT = {
    "pest_type": {
        "整屋除虫": "1",
        "部分除虫": "2",
    },
    "purge_type": {
        "只除一般害虫": "1628477163",
    },
    "house_type_pest": {
        "Apartment": "1626845849",
    },
    "house_status": {
        "正在入住": "1",
        "即将退房": "3",
    },
    "room_type": {
        "一房": "1626846771",
        "两房": "1626846800",
        "三房": "1626846863",
        "四房": "1626846916",
    },
}

PEST_VEHICLES = {
    "Erin队伍": "1627104679",
}


def create_pest_order(session: requests.Session, params: dict) -> dict:
    """Create a pest control (除虫) order."""
    r = session.get(
        f"{BASE_URL}/pest/Pest/addView",
        headers={"Referer": f"{BASE_URL}/pest/Pest"},
    )
    soup = BeautifulSoup(r.text, "html.parser")
    form = {}
    for inp in soup.find_all("input"):
        n = inp.get("name", "")
        if n:
            form[n] = inp.get("value", "")
    for sel in soup.find_all("select"):
        n = sel.get("name", "")
        if not n:
            continue
        selected = sel.find("option", selected=True)
        form[n] = selected.get("value", "0") if selected else "0"

    form.update({
        "order_type": params.get("order_type", "1"),
        "member_name": params.get("member_name", ""),
        "member_phone": params.get("member_phone", ""),
        "service_date": params.get("service_date", ""),
        "service_time": params.get("service_time", "08:00:00"),
        "estimated_time": params.get("estimated_time", "2"),
        "pest_type": PEST_DICT["pest_type"].get(
            params.get("pest_type", "整屋除虫"), "1"),
        "purge_type": params.get("purge_type", "1628477163"),
        "vehicle": params.get("vehicle", "1627104679"),
        "house_type": PEST_DICT["house_type_pest"].get(
            params.get("house_type", "Apartment"), "1626845849"),
        "house_status": PEST_DICT["house_status"].get(
            params.get("house_status", "正在入住"), "1"),
        "room_type": PEST_DICT["room_type"].get(
            params.get("room_type", "两房"), "1626846800"),
        # Address
        "address_name": params.get("address_name", params.get("member_name", "")),
        "address_phone": params.get("address_phone", params.get("member_phone", "")),
        "address_street": params.get("address_street", ""),
        "address_suburb": params.get("address_suburb", ""),
        "address_state": params.get("address_state", "NSW"),
        "address_postcode": params.get("address_postcode", ""),
        # Defaults
        "source": params.get("source", "1566883592"),
        "channel": params.get("channel", "1573873696"),
        "company": params.get("company", "1"),
        "cooperation": "0",
        "wechat": params.get("wechat", ""),
        "worker": "0",
        "is_verify": "0",
        "is_xhs_wechat": "0",
    })

    form.pop("final_amount", None)

    headers = ajax_headers(f"{BASE_URL}/pest/Pest/addView")

    r1 = session.post(f"{BASE_URL}/pest/Pest/verify_schedule",
                      data=form, headers=headers)
    resp1 = r1.json()
    if not resp1.get("success") and "冲突" not in resp1.get("msg", ""):
        return {"success": False, "msg": f"Schedule check failed: {resp1.get('msg')}"}

    r2 = session.post(f"{BASE_URL}/pest/Pest/add", data=form, headers=headers)
    resp2 = r2.json()
    if not resp2.get("success"):
        return {"success": False, "msg": f"Create failed: {resp2.get('msg')}"}

    order_number = str(resp2.get("data", ""))
    short_id = order_number
    try:
        r3 = session.get(
            f"{BASE_URL}/pest/Pest/PestInfo?order_number={order_number}",
            headers={"Referer": f"{BASE_URL}/pest/Pest/index"},
        )
        m = re.search(r'order_id[^>]*value="([^"]+)"', r3.text)
        if m:
            short_id = m.group(1)
        else:
            m2 = re.search(r"P\d+", r3.text)
            if m2:
                short_id = m2.group(0)
    except Exception:
        pass

    return {"success": True, "msg": "创建除虫订单成功",
            "order_number": order_number, "short_id": short_id}


# ─── Cleaning Orders (退房/大扫除/专项) ──────────────────────────

CLEAN_VEHICLES = {
    "Aini车": "1566441763",   # 清洁部Aini车-ARF55P
}

CLEAN_TYPES = {
    "退房清洁": "eolClean",
    "大扫除": "swuClean",
    "专项清洁": "splClean",
}


def create_cleaning_order(session: requests.Session, clean_type: str, params: dict) -> dict:
    """Create a cleaning order. clean_type: eolClean/swuClean/splClean."""
    ctype = CLEAN_TYPES.get(clean_type, "eolClean")
    addview_url = f"{BASE_URL}/clean/{ctype}/addView"
    referer = f"{BASE_URL}/clean/{ctype.capitalize()}"

    r = session.get(addview_url, headers={"Referer": referer})
    soup = BeautifulSoup(r.text, "html.parser")
    form = {}
    for inp in soup.find_all("input"):
        n = inp.get("name", "")
        if n:
            form[n] = inp.get("value", "")
    for sel in soup.find_all("select"):
        n = sel.get("name", "")
        if not n:
            continue
        selected = sel.find("option", selected=True)
        form[n] = selected.get("value", "0") if selected else "0"

    base = {
        "order_type": params.get("order_type", "1"),
        "member_name": params.get("member_name", ""),
        "member_phone": params.get("member_phone", ""),
        "service_date": params.get("service_date", ""),
        "service_time": params.get("service_time", "08:00:00"),
        "estimated_time": params.get("estimated_time", "2"),
        # Address
        "address_name": params.get("address_name", params.get("member_name", "")),
        "address_phone": params.get("address_phone", params.get("member_phone", "")),
        "address_street": params.get("address_street", ""),
        "address_suburb": params.get("address_suburb", ""),
        "address_state": params.get("address_state", "NSW"),
        "address_postcode": params.get("address_postcode", ""),
        # Defaults
        "source": params.get("source", "1566883592"),
        "channel": params.get("channel", "1573873696"),
        "company": params.get("company", "1"),
        "cooperation": "0",
        "wechat": params.get("wechat", ""),
        "worker": "0",
        "is_verify": "0",
        "is_xhs_wechat": "0",
    }

    if clean_type == "大扫除":
        base.update({
            "vehicle": params.get("vehicle", "1566441763"),
            "floor": params.get("floor", "1551412462"),
            "parking": params.get("parking", "1551410087"),
            "house_type": params.get("house_type", "1552109724"),
            "house_layout": params.get("house_layout", "1562650449"),
            "is_duplex": "0",
            "duplex_floor": "0",
            "carpet": "0",
        })
    elif clean_type == "退房清洁":
        base.update({
            "vehicle": params.get("vehicle", "1566441763"),
            "floor": params.get("floor", "1551412462"),
            "parking": params.get("parking", "1551410087"),
            "house_type": params.get("house_type", "1552109724"),
            "carpet": params.get("carpet", "0"),
            "bedroom": params.get("bedroom", "1"),
            "bathroom": params.get("bathroom", "1"),
            "toiletroom": params.get("toiletroom", "1"),
        })
    elif clean_type == "专项清洁":
        base.update({
            "clean_type": "1",
            "vehicle": params.get("vehicle", "1566441763"),
            "floor": params.get("floor", "1551412462"),
            "parking": params.get("parking", "1551410087"),
        })

    form.update(base)
    form.pop("final_amount", None)

    headers = ajax_headers(addview_url)

    # All cleaning types share the same verify_schedule endpoint
    r1 = session.post(f"{BASE_URL}/clean/eolClean/verify_schedule",
                      data=form, headers=headers)
    resp1 = r1.json()
    if not resp1.get("success") and "冲突" not in resp1.get("msg", ""):
        return {"success": False, "msg": f"Schedule check failed: {resp1.get('msg')}"}

    r2 = session.post(f"{BASE_URL}/clean/{ctype}/add", data=form, headers=headers)
    resp2 = r2.json()
    if not resp2.get("success"):
        return {"success": False, "msg": f"Create failed: {resp2.get('msg')}"}

    order_number = str(resp2.get("data", ""))
    short_id = order_number
    try:
        info_url = f"{BASE_URL}/clean/{ctype}/{ctype}Info?order_number={order_number}"
        r3 = session.get(info_url, headers={"Referer": referer + "/index"})
        # Try order_id input first
        m = re.search(r'order_id[^>]*value="([^"]+)"', r3.text)
        if m:
            short_id = m.group(1)
        else:
            m2 = re.search(r"([A-Z]{2}\d+)", r3.text)
            if m2:
                short_id = m2.group(0)
    except Exception:
        pass

    return {"success": True, "msg": f"创建{clean_type}订单成功",
            "order_number": order_number, "short_id": short_id}


# ─── Housekeeper Orders ───────────────────────────────────────────

HK_SERVICES = {
    "Handyman杂工": "4",
    "除草园艺": "30",
}

HK_VEHICLES = {
    "Rick队伍": "1631510578",
    "Sam队伍": "1631510605",
    "Macky队伍": "1631933933",
    "Enriched Green队伍": "1643172289",
}


def create_hk_order(session: requests.Session, params: dict) -> dict:
    """Create a housekeeper (管家) order."""
    r = session.get(
        f"{BASE_URL}/housekeeper/HK/addView",
        headers={"Referer": f"{BASE_URL}/housekeeper/HK"},
    )
    soup = BeautifulSoup(r.text, "html.parser")
    form = {}
    for inp in soup.find_all("input"):
        n = inp.get("name", "")
        if n:
            form[n] = inp.get("value", "")
    for sel in soup.find_all("select"):
        n = sel.get("name", "")
        if not n:
            continue
        selected = sel.find("option", selected=True)
        form[n] = selected.get("value", "0") if selected else "0"

    service_name = params.get("hk_service", "Handyman杂工")
    hk_service_id = HK_SERVICES.get(service_name, "4")
    vehicle = "1643172289" if service_name == "除草园艺" else "1631510578"

    form.update({
        "order_type": params.get("order_type", "1"),
        "member_name": params.get("member_name", ""),
        "member_phone": params.get("member_phone", ""),
        "service_date": params.get("service_date", ""),
        "service_time": params.get("service_time", "08:00:00"),
        "hk_service_id": hk_service_id,
        "vehicle": params.get("vehicle", vehicle),
        "estimated_time": params.get("estimated_time", "2"),
        # Address
        "address_name": params.get("address_name", params.get("member_name", "")),
        "address_phone": params.get("address_phone", params.get("member_phone", "")),
        "address_street": params.get("address_street", ""),
        "address_suburb": params.get("address_suburb", ""),
        "address_state": params.get("address_state", "NSW"),
        "address_postcode": params.get("address_postcode", ""),
        # Defaults
        "source": params.get("source", "1566883592"),
        "channel": params.get("channel", "1573873696"),
        "company": params.get("company", "1"),
        "cooperation": "0",
        "wechat": params.get("wechat", ""),
        "worker": "0",
        "is_verify": "0",
        "is_xhs_wechat": "0",
    })

    form.pop("final_amount", None)
    form.pop("other_amount", None)

    headers = ajax_headers(f"{BASE_URL}/housekeeper/HK/addView")

    r1 = session.post(f"{BASE_URL}/housekeeper/HK/verify_schedule",
                      data=form, headers=headers)
    resp1 = r1.json()
    if not resp1.get("success") and "冲突" not in resp1.get("msg", ""):
        return {"success": False, "msg": f"Schedule check: {resp1.get('msg')}"}

    r2 = session.post(f"{BASE_URL}/housekeeper/HK/add", data=form, headers=headers)
    resp2 = r2.json()
    if not resp2.get("success"):
        return {"success": False, "msg": f"Create failed: {resp2.get('msg')}"}

    order_number = str(resp2.get("data", ""))
    short_id = order_number
    try:
        r3 = session.get(
            f"{BASE_URL}/housekeeper/HK/HKInfo?order_number={order_number}",
            headers={"Referer": f"{BASE_URL}/housekeeper/HK/index"},
        )
        m = re.search(r"([A-Z]{2}\d+)", r3.text)
        if m:
            short_id = m.group(0)
    except Exception:
        pass

    return {"success": True, "msg": "创建管家订单成功",
            "order_number": order_number, "short_id": short_id}


# ─── Schedule Query ───────────────────────────────────────────────

def get_moving_schedule(session: requests.Session, date: str) -> list[dict]:
    """Get moving schedule for a given date."""
    r = session.post(
        f"{BASE_URL}/move/Schedule_HomeMove/listPage",
        data={"service_date": date},
        headers={
            **ajax_headers(f"{BASE_URL}/move/homeMove/index"),
            "Accept": "application/json",
        },
    )
    data = r.json()
    if isinstance(data, dict):
        rows = data.get("data", data.get("rows", []))
    else:
        rows = data if isinstance(data, list) else []
    return rows


# ─── Order Query ──────────────────────────────────────────────────

def get_order_list(session: requests.Session, endpoint: str,
                   service_date: str = "", limit: int = 20) -> list[dict]:
    """Get order list from a specific endpoint."""
    url = f"{BASE_URL}/{endpoint}/listPage?limit={limit}&offset=0"
    if service_date:
        url += f"&service_date={service_date}"
    r = session.get(url, headers={
        "X-Requested-With": "XMLHttpRequest",
        "Referer": f"{BASE_URL}/{endpoint}/index",
        "Accept": "application/json",
    })
    try:
        data = r.json()
        return data.get("rows", data.get("data", []))
    except Exception:
        return []
