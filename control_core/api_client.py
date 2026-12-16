"""HTTP-клиент для взаимодействия с облачным сервером InverBot."""

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import List, Tuple

from control_core.config import load_config, normalize_code


def _api_get(path: str, timeout: int = 12) -> dict:
    cfg = load_config()
    base = str(cfg.get("cloud_base_url") or "https://inverscan-bot.onrender.com").rstrip("/")
    req = urllib.request.Request(f"{base}{path}", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8", errors="ignore"))
            if isinstance(body, dict) and body.get("error"):
                raise RuntimeError(str(body["error"])) from None
        except RuntimeError:
            raise
        except Exception:
            pass
        raise RuntimeError(f"Ошибка сервера ({e.code})") from None


def _api_post(path: str, payload: dict, timeout: int = 15) -> dict:
    cfg = load_config()
    base = str(cfg.get("cloud_base_url") or "https://inverscan-bot.onrender.com").rstrip("/")
    req = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Upload-Secret": str(cfg.get("upload_secret") or ""),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8", errors="ignore"))
            if isinstance(body, dict) and body.get("error"):
                raise RuntimeError(str(body["error"])) from None
        except RuntimeError:
            raise
        except Exception:
            pass
        raise RuntimeError(f"Ошибка сервера ({e.code})") from None


def fetch_branches_with_status() -> Tuple[List[str], set]:
    try:
        data = _api_get("/api/branches", timeout=10)
        brs = [str(x) for x in (data.get("branches") or [])]
        opn = {str(x) for x in (data.get("open_branches") or [])}
        if brs:
            return brs, opn
    except Exception:
        pass
    return list(load_config().get("branches") or [f"S{i:02d}" for i in range(1, 22)]), set()


def fetch_branches() -> List[str]:
    brs, _opn = fetch_branches_with_status()
    return brs


def fetch_branch_status(branch: str) -> dict:
    qs = urllib.parse.urlencode({"branch": branch})
    return _api_get(f"/api/admin/branch-status?{qs}", timeout=10)


def send_session_action(action: str, session_id: str = "", branch: str = "", pin: str = "") -> dict:
    return _api_post(
        "/api/admin/session-action",
        {"action": action, "session_id": session_id, "branch": branch, "pin": pin},
        timeout=20,
    )


def fetch_live_lookup(branch: str, query: str) -> dict:
    qs = urllib.parse.urlencode({"branch": branch, "query": normalize_code(query)})
    return _api_get(f"/api/admin/live-lookup?{qs}", timeout=12)


def download_branch_excel(branch: str, target_dept: str = "__ALL__") -> Tuple[bytes, str, dict]:
    """Скачивает сводный Excel-файл филиала с сервера бота (идентично выгрузке из Telegram-бота)."""
    q = urllib.parse.urlencode({"branch": branch, "dept": target_dept})
    data = _api_get(f"/api/admin/download-branch?{q}", timeout=45)
    b64 = data.get("xlsx_b64") or ""
    if not b64:
        raise RuntimeError(data.get("error") or "Сервер не вернул Excel-файл.")
    return base64.b64decode(b64), str(data.get("filename") or f"InverScan_{branch}.xlsx"), (data.get("stats") or {})


def run_branch_reconcile(branch: str, ostatka_bytes: bytes, target_dept: str = "__ALL__") -> Tuple[bytes, str, dict]:
    """Отправляет ostatka.xlsx филиала на сервер бота и получает готовый Excel-файл Сверки 1С."""
    payload = {
        "branch": branch,
        "dept": target_dept,
        "ostatka_b64": base64.b64encode(ostatka_bytes).decode("ascii"),
    }
    data = _api_post("/api/admin/reconcile", payload, timeout=60)
    b64 = data.get("xlsx_b64") or ""
    if not b64:
        raise RuntimeError(data.get("error") or "Сервер не вернул файл сверки.")
    return base64.b64decode(b64), str(data.get("filename") or f"Sverka_{branch}.xlsx"), (data.get("stats") or {})


def get_cloud_base_url() -> str:
    cfg = load_config()
    return str(cfg.get("cloud_base_url") or "https://inverscan-bot.onrender.com").rstrip("/")


def send_admin_message(message: str, branch: str) -> dict:
    """Отправляет мгновенное сообщение на все активные ПК филиала."""
    return _api_post(
        "/api/admin/session-action",
        {
            "action": "send_msg",
            "branch": branch,
            "message": message.strip(),
        },
        timeout=12,
    )


def fetch_session_items(session_id: str) -> dict:
    """Получает все отсканированные позиции конкретного сеанса (живой просмотр)."""
    q = urllib.parse.urlencode({"session_id": session_id})
    return _api_get(f"/api/admin/session-items?{q}", timeout=20)


def fetch_shelf_map(branch: str) -> dict:
    """Получает карту стеллажей филиала (завершено / в работе / пропущено)."""
    q = urllib.parse.urlencode({"branch": branch})
    return _api_get(f"/api/admin/shelf-map?{q}", timeout=20)


def fetch_location_items(branch: str, loc: str) -> dict:
    """Получает список всех товаров, отсканированных на конкретном стеллаже."""
    q = urllib.parse.urlencode({"branch": branch, "loc": loc})
    return _api_get(f"/api/admin/location-items?{q}", timeout=20)


def fetch_branch_items(branch: str) -> dict:
    qs = urllib.parse.urlencode({"branch": branch})
    return _api_get(f"/api/admin/branch-items?{qs}", timeout=20)
