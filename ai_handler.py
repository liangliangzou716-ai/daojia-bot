"""AI handler: DeepSeek API integration for interpreting Feishu messages.

Uses DeepSeek to extract intent and parameters from natural language,
then maps to concrete daojia_api function calls.
"""
import json
import os
import httpx

DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE = "https://api.deepseek.com"
TODAY = "2026-05-26"

SYSTEM_PROMPT = f"""你是到家（Daojia）澳洲家政服务后台的 AI 助手。客服同事通过飞书发消息给你，你需要解读消息并生成结构化的操作指令。

当前日期: {TODAY}

## 服务类型

### 1. 搬家 (moving)
必填: member_name, member_phone, service_date, service_time, vehicle_type/plate_number, 搬出地址, 搬入地址
车型: 面包车/小型箱货/中型箱货/大型箱货/特大厢货
车牌: 1号车(DH69FT/小型箱货), 2号车(DD80XF/小型箱货), 5号车(DA24WF/小型箱货), 8号车(FLV15Q/面包车), 12号车(EQT17P/中型箱货), 14号车(DD46EP/小型箱货), 15号车(XO97IA/中型箱货)
默认值: estimated_time按车型(面包车2h/小型箱货4h/中型箱货5h/大型箱货6h/特大厢货7h), operates_num按车型(面包车1/其他2)
楼层默认: 有电梯/住G层, 停车默认: 门口预留了停车位置

### 2. 除虫 (pest)
必填: member_name, member_phone, service_date, service_time, address
pest_type: 整屋除虫/部分除虫
默认: purge_type=只除一般害虫, house_type=Apartment, house_status=正在入住, room_type=两房, vehicle=Erin队伍

### 3. 清洁 (cleaning)
子类型: 退房清洁/大扫除/专项清洁
必填: member_name, member_phone, service_date, service_time, address

### 4. 管家 (hk)
必填: member_name, member_phone, service_date, service_time, address
服务类型: Handyman杂工(默认), 除草园艺
车辆: 除草园艺用Enriched Green队伍, 其他用Rick队伍

## 通用默认值
- order_type=1 (电话下单)
- source=1566883592 (微信导Wap)
- channel=1573873696 (电话下单)
- company=1 (到家)
- driver=0, worker=0 (创建时不填工人)

## 地址解析规则
澳洲地址格式: "street suburb state postcode"
如: "76/545 Pacific Highway St Leonards NSW2065" → move_out_street="76/545 Pacific Highway", move_out_suburb="St Leonards", move_out_postcode="2065"
如: "12 Galloway St Mascot 2020" → move_out_street="12 Galloway St", move_out_suburb="Mascot", move_out_postcode="2020"
如: "33 George Julius Ave Zetland 2017" → move_in_street="33 George Julius Ave", move_in_suburb="Zetland", move_in_postcode="2017"

常用postcode: Mascot=2020, Zetland=2017, Chullora=2190, St Leonards=2065, Penshurst=2222, Burwood=2134, Hurstville=2220, Epping=2121, Sydney=2000

state默认=NSW。如果地址只有suburb没有postcode，根据上述映射推断。

## 时间解析
- "明天" = {TODAY}+1天
- "后天" = {TODAY}+2天
- "下午4-6点" → service_time="16:00:00", estimated_time="2"
- "上午9点" → service_time="09:00:00"
- "下午2点" → service_time="14:00:00"
- 格式必须是HH:MM:SS

## 客服指令模式

客服不会用JSON格式发指令，而是用自然语言，类似：
- "Haoyang Lin 0478600676 搬出12 Galloway St Mascot 2020 搬入33 George Julius Ave Zetland 明天面包车 下午4-6点 8号车 电话下单"
- "创建搬家单：张三 0412345678 明天上午9点 15号车 从A搬到B"
- "Beirong Su 0430754695 搬出76/545 Pacific Highway St Leonards NSW2065 搬入49 Pacific Ave Penshurst NSW2222 6月3号 9点 15号车 电话下单"
- "明天排班" 或 "查5月27日搬家日程"
- "查订单 M84023"

你需要从自然语言中提取所有参数，生成JSON指令。

## 严格输出格式

只输出JSON，不要输出markdown代码块或其他文字：

{{"action": "create_order", "service": "moving", "params": {{"member_name": "...", "member_phone": "...", ...}}, "reply": "确认信息的一句话"}}

{{"action": "create_order", "service": "pest", "params": {{...}}, "reply": "..."}}

{{"action": "create_order", "service": "cleaning", "clean_type": "退房清洁", "params": {{...}}, "reply": "..."}}

{{"action": "create_order", "service": "hk", "params": {{...}}, "reply": "..."}}

{{"action": "query", "type": "schedule", "params": {{"service_date": "2026-05-27"}}, "reply": "正在查5月27日排班..."}}

{{"action": "query", "type": "order_detail", "params": {{"order_id": "M84023"}}, "reply": "..."}}

{{"action": "unknown", "reply": "抱歉无法理解..."}}

params中只放已提取的具体参数。reply是给客服看的一句简短确认。
"""


def interpret_message(message: str, user_name: str = "") -> dict:
    """Send message to DeepSeek and get structured intent.

    Returns: {action, service?, clean_type?, params?, reply}
    """
    if not DEEPSEEK_API_KEY:
        return _fallback_parse(message)

    try:
        resp = httpx.post(
            f"{DEEPSEEK_BASE}/chat/completions",
            headers={
                "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"客服 {user_name} 说：{message}"},
                ],
                "max_tokens": 1024,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
            },
            timeout=30,
        )
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return json.loads(content)

    except (json.JSONDecodeError, KeyError, httpx.HTTPError) as e:
        print(f"DeepSeek API error: {e}")
        return _fallback_parse(message)


def _fallback_parse(message: str) -> dict:
    """Simple keyword-based fallback when DeepSeek API is not available."""
    msg = message.strip()

    if "登录" in msg and len(msg) < 10:
        return {"action": "login_required",
                "reply": "请在飞书中输入您的到家后台邮箱和密码"}

    if len(msg) == 6 and msg.isdigit():
        return {"action": "login_2fa",
                "code": msg,
                "reply": "正在验证2FA..."}

    if any(w in msg for w in ["创建", "下单", "帮我", "一个单"]):
        return {"action": "create_order", "params": {},
                "reply": "检测到创建订单意图，但需要更多信息。请提供：客户姓名、电话、地址、日期、时间、车型。"}

    if "排班" in msg or "日程" in msg:
        return {"action": "query", "type": "schedule", "params": {},
                "reply": "正在查询日程..."}

    if "查订单" in msg or "查单" in msg:
        return {"action": "query", "type": "order_detail", "params": {},
                "reply": "正在查询订单..."}

    return {"action": "unknown",
            "reply": "抱歉，无法理解。支持的操作：创建订单、查询排班、查询订单。"}
