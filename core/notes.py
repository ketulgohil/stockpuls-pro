import json
import os
from datetime import datetime
from typing import Optional


NOTES_FILE = "data/stock_notes.json"


def load_notes():
    from core.state_store import load_state
    data = load_state("stock_notes", fallback_path=NOTES_FILE, default=lambda: {"notes": {}})
    return data if isinstance(data, dict) else {"notes": {}}


def save_notes(data):
    from core.state_store import save_state
    save_state("stock_notes", data, cache_path=NOTES_FILE)


def get_notes(symbol: str) -> list:
    data = load_notes()
    return data.get("notes", {}).get(symbol, [])


def add_note(symbol: str, note: str, category: str = "general") -> dict:
    data = load_notes()
    if symbol not in data.get("notes", {}):
        data.setdefault("notes", {})[symbol] = []
    
    note_entry = {
        "id": len(data["notes"][symbol]) + 1,
        "note": note,
        "category": category,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")
    }
    
    data["notes"][symbol].append(note_entry)
    save_notes(data)
    return note_entry


def delete_note(symbol: str, note_id: int) -> bool:
    data = load_notes()
    if symbol in data.get("notes", {}):
        data["notes"][symbol] = [n for n in data["notes"][symbol] if n["id"] != note_id]
        save_notes(data)
        return True
    return False


def get_all_notes() -> dict:
    data = load_notes()
    result = []
    for symbol, notes in data.get("notes", {}).items():
        for note in notes:
            result.append({
                "symbol": symbol,
                **note
            })
    result.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return {"notes": result, "count": len(result)}
