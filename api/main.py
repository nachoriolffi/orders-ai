import base64
import json
import os
import sqlite3
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from google import genai

load_dotenv()

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-helium")
ORDER_SCHEMA = {
    "type": "object",
    "properties": {
        "order_number": {"type": ["string", "null"]},
        "customer": {"type": ["string", "null"]},
        "date": {"type": ["string", "null"]},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit_price": {"type": "number"},
                },
                "required": ["description", "quantity", "unit_price"],
            },
        },
        "total": {"type": ["number", "null"]},
    },
    "required": ["order_number", "customer", "date", "items", "total"],
}

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(
            503,
            "Falta GEMINI_API_KEY. Creá una clave gratuita en Google AI Studio y configurala en api/.env",
        )
    return genai.Client(api_key=api_key)


def db():
    con = sqlite3.connect("orders.db")
    con.execute(
        "CREATE TABLE IF NOT EXISTS orders "
        "(id INTEGER PRIMARY KEY, data TEXT, status TEXT)"
    )
    return con


def extract(pdf: bytes) -> dict:
    client = get_client()
    interaction = client.interactions.create(
        model=GEMINI_MODEL,
        input=[
            {
                "type": "document",
                "data": base64.b64encode(pdf).decode("utf-8"),
                "mime_type": "application/pdf",
            },
            {
                "type": "text",
                "text": (
                    "Extract the purchase order data as JSON with keys "
                    "order_number, customer, date, items (description, quantity, unit_price), total."
                ),
            },
        ],
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ORDER_SCHEMA,
        },
    )
    text = interaction.output_text or ""
    return json.loads(text)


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
