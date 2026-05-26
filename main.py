"""Main FastAPI server for Daojia Feishu Bot.

Routes:
  GET  /health          - Health check
  POST /feishu/callback - Feishu event subscription webhook
"""
import json
import os
import time
import logging

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

import daojia_api as api
import session_store as sessions
from feishu_handler import (
    handle_event,
    send_text_message,
    verify_signature,
)
from ai_handler import interpret_message

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Daojia Feishu Bot")

# Per-user login state: {open_id: {state: IDLE|AWAITING_EMAIL|AWAITING_PASSWORD|AWAITING_2FA, email: str, password: str, login_session: requests.Session}}
_login_state: dict = {}


@app.get("/health")
def health():
    return {"status": "ok", "active_users": sessions.get_active_users()}


@app.post("/feishu/callback")
async def feishu_callback(request: Request):
    """Main webhook endpoint for Feishu event subscription."""
    body_bytes = await request.body()
    body_str = body_bytes.decode("utf-8")

    # Optional: verify signature
    timestamp = request.headers.get("x-lark-request-timestamp", "")
    nonce = request.headers.get("x-lark-request-nonce", "")
    signature = request.headers.get("x-lark-signature", "")
    if timestamp and nonce and signature:
        if not verify_signature(timestamp, nonce, body_str, signature):
            return JSONResponse({"code": -1, "msg": "signature mismatch"}, status_code=401)

    try:
        body = json.loads(body_str)
    except json.JSONDecodeError:
        return JSONResponse({"code": -1, "msg": "invalid json"}, status_code=400)

    # Feishu sends a challenge for URL verification
    if body.get("type") == "url_verification":
        return JSONResponse({"challenge": body.get("challenge", "")})

    # Handle events
    event_header = body.get("header", {})
    event_type = event_header.get("event_type", "")

    if event_type == "im.message.receive_v1":
        event = body.get("event", {})
        result = handle_event(event)
        if not result:
            return JSONResponse({"code": 0})

        open_id = result.get("open_id", "")
        message_text = result.get("content", "")
        user_name = result.get("user_name", "")
        message_id = result.get("message_id", "")

        logger.info(f"Message from {user_name}({open_id}): {message_text}")

        # Process the message
        reply = await process_message(open_id, message_text, user_name)
        if reply:
            send_text_message(open_id, reply)

    return JSONResponse({"code": 0})


async def process_message(open_id: str, text: str, user_name: str) -> str | None:
    """Process a message from a Feishu user. Returns reply text or None."""

    # --- Login flow ---
    state = _login_state.get(open_id, {})

    if state.get("state") == "AWAITING_EMAIL":
        email = text.strip()
        state["email"] = email
        state["state"] = "AWAITING_PASSWORD"
        _login_state[open_id] = state
        return "请输入密码"

    if state.get("state") == "AWAITING_PASSWORD":
        password = text.strip()
        email = state.get("email", "")
        state["password"] = password
        # Try login without 2FA first
        login_sess = api.make_session({})
        api.login_step1(login_sess)
        result = api.login_step2(login_sess, email, password)
        logger.info(f"Login step2 for {email}: {result}")

        if result.get("success"):
            # No 2FA needed (unlikely but handle it)
            cookies = api.get_session_cookies(login_sess)
            sessions.save_session(open_id, cookies, email, user_name)
            state["state"] = "IDLE"
            _login_state[open_id] = state
            return f"登录成功！欢迎 {user_name}，您现在可以发送指令了。"
        else:
            # 2FA required
            state["login_session"] = login_sess
            state["state"] = "AWAITING_2FA"
            _login_state[open_id] = state
            return "需要2FA验证码，请输入手机上收到的6位数字验证码"

    if state.get("state") == "AWAITING_2FA":
        code = text.strip()
        email = state.get("email", "")
        password = state.get("password", "")
        login_sess = state.get("login_session")
        if not login_sess:
            login_sess = api.make_session({})
            api.login_step1(login_sess)
            api.login_step2(login_sess, email, password)

        result = api.login_2fa(login_sess, email, password, code)
        if result.get("success"):
            cookies = api.get_session_cookies(login_sess)
            sessions.save_session(open_id, cookies, email, user_name)
            state["state"] = "IDLE"
            _login_state[open_id] = state
            return f"登录成功！欢迎 {user_name}，您现在可以发送指令了。"
        else:
            return f"验证码错误: {result.get('msg', '请重试')}。请重新输入验证码"

    # --- Commands when logged in ---
    if text == "登录":
        state["state"] = "AWAITING_EMAIL"
        _login_state[open_id] = state
        return "请输入您的到家后台邮箱"

    if text == "退出":
        sessions.clear_session(open_id)
        _login_state.pop(open_id, None)
        return "已退出登录"

    if text == "我是谁":
        sess = sessions.get_session(open_id)
        if sess:
            return f"当前登录: {sess.get('name', sess.get('email', '未知'))}"
        return '未登录，请发送"登录"开始'

    # --- Check login ---
    if sessions.is_session_expired(open_id):
        state["state"] = "AWAITING_EMAIL"
        _login_state[open_id] = state
        return "您的会话已过期，请重新登录。请输入您的到家后台邮箱"

    sess = sessions.get_session(open_id)
    if not sess:
        state["state"] = "AWAITING_EMAIL"
        _login_state[open_id] = state
        return "请先登录。请输入您的到家后台邮箱"

    user_session = api.make_session(sess["cookies"])

    # --- AI interpretation ---
    intent = interpret_message(text, user_name)
    action = intent.get("action", "unknown")

    if action == "unknown":
        return intent.get("reply", "抱歉，无法理解。")

    if action == "create_order":
        return execute_create_order(user_session, intent)

    if action == "query":
        return execute_query(user_session, intent)

    return intent.get("reply", "")


def execute_create_order(session, intent: dict) -> str:
    """Execute a create_order intent."""
    service = intent.get("service", "moving")
    params = intent.get("params", {})
    reply_prefix = intent.get("reply", "") + "\n"

    try:
        if service == "moving":
            result = api.create_moving_order(session, params)
        elif service == "pest":
            result = api.create_pest_order(session, params)
        elif service == "cleaning":
            clean_type = intent.get("clean_type", "退房清洁")
            result = api.create_cleaning_order(session, clean_type, params)
        elif service == "hk":
            result = api.create_hk_order(session, params)
        else:
            return f"不支持的服务类型: {service}"

        if result.get("success"):
            short_id = result.get("short_id", result.get("order_number", ""))
            return f"{reply_prefix}订单号: {short_id}"
        else:
            return f"创建失败: {result.get('msg', '未知错误')}"
    except Exception as e:
        logger.exception(f"Create order failed: {e}")
        return f"创建订单时出错: {str(e)}"


def execute_query(session, intent: dict) -> str:
    """Execute a query intent."""
    qtype = intent.get("type", "")
    params = intent.get("params", {})

    try:
        if qtype == "schedule":
            date = params.get("service_date", "")
            if not date:
                return "请指定查询日期"
            rows = api.get_moving_schedule(session, date)
            if not rows:
                return f"{date} 暂无搬家日程"
            lines = [f"{date} 搬家日程:"]
            for item in rows[:20]:
                title = item.get("title", "")
                schedule = item.get("schedule", {})
                if isinstance(schedule, dict):
                    for key, entry in schedule.items():
                        if isinstance(entry, dict):
                            lines.append(f"  {title}: {entry.get('start','')}-{entry.get('end','')} {entry.get('text','')[:50]}")
                else:
                    lines.append(f"  {title}: 空闲")
            return "\n".join(lines[:25])

        elif qtype == "order_detail":
            return "订单详情查询功能开发中"

        else:
            return "查询功能开发中"
    except Exception as e:
        logger.exception(f"Query failed: {e}")
        return f"查询出错: {str(e)}"


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
