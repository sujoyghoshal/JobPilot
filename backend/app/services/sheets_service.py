"""Google Sheets daily report: one spreadsheet, one tab per day (YYYY-MM-DD)."""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .. import settings_store
from ..config import get_settings
from .google_auth import get_credentials
from .reports import COLUMNS, EMAIL_COLORS, STATUS_COLORS


def _rgb(hex_color: str) -> Dict[str, float]:
    return {"red": int(hex_color[0:2], 16) / 255, "green": int(hex_color[2:4], 16) / 255, "blue": int(hex_color[4:6], 16) / 255}


def _spreadsheet_id(db: Session, svc) -> str:
    sid = get_settings().google_sheet_id or settings_store.get_all(db).get("_google_sheet_id")
    if sid:
        return sid
    created = svc.spreadsheets().create(body={"properties": {"title": "JobPilot AI – Job Applications"}},
                                        fields="spreadsheetId").execute()
    settings_store.set_value(db, "_google_sheet_id", created["spreadsheetId"])
    db.commit()
    return created["spreadsheetId"]


def sync_daily_sheet(db: Session, rows: List[Dict[str, Any]], day: Optional[date] = None) -> Dict[str, Any]:
    from googleapiclient.discovery import build
    svc = build("sheets", "v4", credentials=get_credentials(db), cache_discovery=False)
    sid = _spreadsheet_id(db, svc)
    tab = (day or date.today()).isoformat()
    meta = svc.spreadsheets().get(spreadsheetId=sid).execute()
    sheet = next((s for s in meta["sheets"] if s["properties"]["title"] == tab), None)
    if sheet is None:
        res = svc.spreadsheets().batchUpdate(spreadsheetId=sid, body={"requests": [
            {"addSheet": {"properties": {"title": tab, "index": 0, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 2}}}}
        ]}).execute()
        sheet_id = res["replies"][0]["addSheet"]["properties"]["sheetId"]
    else:
        sheet_id = sheet["properties"]["sheetId"]
        # Remove old conditional rules so re-syncs don't stack duplicates.
        n_rules = len(sheet.get("conditionalFormats", []))
        if n_rules:
            svc.spreadsheets().batchUpdate(spreadsheetId=sid, body={"requests": [
                {"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": 0}} for _ in range(n_rules)]}).execute()

    headers = [c for c, _ in COLUMNS]
    values = [headers] + [[r.get(h, "") if r.get(h) is not None else "" for h in headers] for r in rows]
    svc.spreadsheets().values().clear(spreadsheetId=sid, range=f"'{tab}'").execute()
    svc.spreadsheets().values().update(spreadsheetId=sid, range=f"'{tab}'!A1", valueInputOption="USER_ENTERED",
                                       body={"values": values}).execute()

    n = len(values)
    col = lambda name: headers.index(name)
    rng = lambda c: {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": max(n, 2), "startColumnIndex": c, "endColumnIndex": c + 1}
    requests: List[Dict[str, Any]] = [
        {"repeatCell": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                        "cell": {"userEnteredFormat": {"backgroundColor": _rgb("1F3A5F"), "textFormat": {"bold": True, "foregroundColor": _rgb("FFFFFF")},
                                                       "wrapStrategy": "WRAP", "verticalAlignment": "MIDDLE"}},
                        "fields": "userEnteredFormat(backgroundColor,textFormat,wrapStrategy,verticalAlignment)"}},
        {"setBasicFilter": {"filter": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": max(n, 2),
                                                 "startColumnIndex": 0, "endColumnIndex": len(headers)}}}},
        {"updateSheetProperties": {"properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 2}},
                                   "fields": "gridProperties(frozenRowCount,frozenColumnCount)"}},
        {"addConditionalFormatRule": {"index": 0, "rule": {"ranges": [rng(col("Match %"))], "gradientRule": {
            "minpoint": {"color": _rgb("F8696B"), "type": "NUMBER", "value": "60"},
            "midpoint": {"color": _rgb("FFEB84"), "type": "NUMBER", "value": "80"},
            "maxpoint": {"color": _rgb("63BE7B"), "type": "NUMBER", "value": "100"}}}}},
    ]
    for status, color in STATUS_COLORS.items():
        requests.append({"addConditionalFormatRule": {"index": 0, "rule": {"ranges": [rng(col("Application Status"))], "booleanRule": {
            "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": status}]}, "format": {"backgroundColor": _rgb(color)}}}}})
    for status, color in EMAIL_COLORS.items():
        requests.append({"addConditionalFormatRule": {"index": 0, "rule": {"ranges": [rng(col("Email Status"))], "booleanRule": {
            "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": status}]}, "format": {"backgroundColor": _rgb(color)}}}}})
    for i, (_name, width) in enumerate(COLUMNS):
        requests.append({"updateDimensionProperties": {"range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                                       "properties": {"pixelSize": int(width * 7)}, "fields": "pixelSize"}})
    svc.spreadsheets().batchUpdate(spreadsheetId=sid, body={"requests": requests}).execute()
    return {"spreadsheet_id": sid, "tab": tab, "rows": len(rows),
            "url": f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid={sheet_id}"}
