import logging
from typing import Any, Dict
from aiohttp import web

logger = logging.getLogger(__name__)


async def cryptomus_webhook(request: web.Request) -> web.Response:
    try:
        payload: Dict[str, Any] = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400)

    invoice_id = (
        payload.get("uuid") or payload.get("payment_uuid") or payload.get("invoice_id")
    )

    if not invoice_id:
        return web.json_response(
            {"ok": False, "error": "missing_invoice_id"}, status=400
        )

    try:
        payment_service = request.app["payment_service"]
        result = await payment_service.check_payment_status(str(invoice_id))
        return web.json_response(
            {"ok": True, "status": result.get("status", "unknown")}
        )
    except Exception as e:
        logger.error(f"Cryptomus webhook error: {e}")
        return web.json_response({"ok": False, "error": "server_error"}, status=500)


async def heleket_webhook(request: web.Request) -> web.Response:
    try:
        payload: Dict[str, Any] = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400)

    invoice_id = payload.get("invoice_id") or payload.get("uuid")

    if not invoice_id:
        return web.json_response(
            {"ok": False, "error": "missing_invoice_id"}, status=400
        )

    try:
        payment_service = request.app["payment_service"]
        result = await payment_service.check_payment_status(str(invoice_id))
        return web.json_response(
            {"ok": True, "status": result.get("status", "unknown")}
        )
    except Exception as e:
        logger.error(f"Heleket webhook error: {e}")
        return web.json_response({"ok": False, "error": "server_error"}, status=500)


def create_webhook_app(payment_service) -> web.Application:
    app = web.Application()
    app["payment_service"] = payment_service
    app.add_routes(
        [
            web.post("/payments/cryptomus/{group_id}", cryptomus_webhook),
            web.post("/payments/heleket/{group_id}", heleket_webhook),
        ]
    )
    return app
