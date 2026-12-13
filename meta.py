"""Meta Business Suite connection layer — Messenger, Instagram, WhatsApp.

Code-ready, NOT live: nothing here connects until Rafid/LifeSpring complete
Meta app setup + app review and put real tokens in .env (see SETUP.md).
Incoming messages flow through the same chat engine, database and handover
logic as the web test chat.

Endpoints (wired in app.py):
  GET  /webhook/meta       Messenger + Instagram verification handshake
  POST /webhook/meta       Messenger + Instagram message events
  GET  /webhook/whatsapp   WhatsApp verification handshake
  POST /webhook/whatsapp   WhatsApp message events

Required .env variables:
  META_VERIFY_TOKEN        any string you invent; paste the same in Meta app
  META_APP_SECRET          app secret, used to verify X-Hub-Signature-256
  PAGE_ACCESS_TOKEN        Facebook Page access token (Messenger send)
  INSTAGRAM_ACCESS_TOKEN   optional; falls back to PAGE_ACCESS_TOKEN
  WHATSAPP_TOKEN           WhatsApp Cloud API access token
  WHATSAPP_PHONE_NUMBER_ID WhatsApp business phone number ID
"""
import hashlib
import hmac
import json
import os
import urllib.request

import agent

GRAPH = "https://graph.facebook.com/v21.0"


def verify_handshake(params):
    """Meta webhook GET verification. Returns challenge string or None."""
    mode = params.get("hub.mode", [None])[0]
    token = params.get("hub.verify_token", [None])[0]
    challenge = params.get("hub.challenge", [None])[0]
    expected = os.environ.get("META_VERIFY_TOKEN", "")
    if mode == "subscribe" and expected and token == expected and challenge:
        return challenge
    return None


def verify_signature(raw_body, signature_header):
    """Verify X-Hub-Signature-256. If no app secret is configured we refuse
    in production mode; for local testing set META_ALLOW_UNSIGNED=1."""
    secret = os.environ.get("META_APP_SECRET", "")
    if not secret:
        return os.environ.get("META_ALLOW_UNSIGNED") == "1"
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header[7:])


def _post_json(url, payload, token):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {token}",
                 "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def send_messenger(recipient_id, text, instagram=False):
    token = (os.environ.get("INSTAGRAM_ACCESS_TOKEN") if instagram else None) \
        or os.environ.get("PAGE_ACCESS_TOKEN", "")
    if not token:
        print("[meta] no PAGE_ACCESS_TOKEN configured; reply not sent")
        return None
    return _post_json(f"{GRAPH}/me/messages", {
        "recipient": {"id": recipient_id},
        "messaging_type": "RESPONSE",
        "message": {"text": text[:2000]},
    }, token)


def send_whatsapp(recipient_wa_id, text):
    token = os.environ.get("WHATSAPP_TOKEN", "")
    phone_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
    if not token or not phone_id:
        print("[meta] WhatsApp token/phone id not configured; reply not sent")
        return None
    return _post_json(f"{GRAPH}/{phone_id}/messages", {
        "messaging_product": "whatsapp",
        "to": recipient_wa_id,
        "type": "text",
        "text": {"body": text[:4096]},
    }, token)


def handle_meta_event(payload):
    """Messenger + Instagram webhook payload -> engine -> reply. Returns count."""
    handled = 0
    obj = payload.get("object", "")
    channel = "instagram" if obj == "instagram" else "messenger"
    for entry in payload.get("entry", []):
        for event in entry.get("messaging", []):
            sender = (event.get("sender") or {}).get("id")
            message = event.get("message") or {}
            text = message.get("text")
            if not sender or not text or message.get("is_echo"):
                continue
            result = agent.handle_message(channel, sender, text)
            send_messenger(sender, result["reply"],
                           instagram=(channel == "instagram"))
            handled += 1
    return handled


def handle_whatsapp_event(payload):
    """WhatsApp Cloud API webhook payload -> engine -> reply. Returns count."""
    handled = 0
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value") or {}
            for message in value.get("messages", []):
                sender = message.get("from")
                text = (message.get("text") or {}).get("body")
                if not sender or not text:
                    continue
                result = agent.handle_message("whatsapp", sender, text)
                send_whatsapp(sender, result["reply"])
                handled += 1
    return handled
