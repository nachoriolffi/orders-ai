import base64
import json
import sqlite3
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from anthropic import Anthropic

load_dotenv()
client = Anthropic()
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def db():
    con = sqlite3.connect("orders.db")
    con.execute(
        "CREATE TABLE IF NOT EXISTS orders "
        "(id INTEGER PRIMARY KEY, data TEXT, status TEXT)"
    )
    return con


def extract(pdf: bytes) -> dict:
    msg = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=4000,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": base64.b64encode(pdf).decode(),
                        },
                    },
                    {
                        "type": "text",
                        "text": (
                            "Return only JSON with keys order_number, "
                            "customer, date, items (description, quantity, unit_price), total."
                        ),
                    },
                ],
            }
        ],
    )
    text = "".join(b.text for b in msg.content if b.type == "text")
    return json.loads(text[text.find("{") : text.rfind("}") + 1])


@app.post("/orders")
def create(file: UploadFile):
    try:
        data = extract(file.file.read())
    except json.JSONDecodeError:
        raise HTTPException(422, "No se pudo leer la orden")
    with db() as con:
        cur = con.execute(
            "INSERT INTO orders (data, status) VALUES (?, 'pending')",
            (json.dumps(data),),
        )
    return {"id": cur.lastrowid, "data": data}


@app.get("/orders")
def list_orders():
    with db() as con:
        rows = con.execute("SELECT id, data, status FROM orders").fetchall()
    return [{"id": i, "data": json.loads(d), "status": s} for i, d, s in rows]


@app.put("/orders/{order_id}/approve")
def approve(order_id: int, data: dict):
    with db() as con:
        cur = con.execute(
            "UPDATE orders SET data = ?, status = 'approved' WHERE id = ?",
            (json.dumps(data), order_id),
        )
    if cur.rowcount == 0:
        raise HTTPException(404, "Orden inexistente")
    return {"ok": True}
