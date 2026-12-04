"""The artifact prototype's estimates, kept on Google Cloud (PLAN.md §55, migration 0029).

The Estimator prototype (prototype/estimator) is a Claude artifact that calculates in the page. It is
separate from the governed application, and this module does one thing for it: keep each person's
documents, whole, in estimate.prototype_document, and hand them back to that person and nobody else.

  GET    /prototype/estimates             your documents, newest first
  PUT    /prototype/estimates/{doc_id}    save one (create or replace), the whole document in `body`
  DELETE /prototype/estimates/{doc_id}    remove one

Nothing here validates, calculates or interprets a document: it is not an estimate of record, no
revision, snapshot, rule set or rate card is involved, and nothing governed reads the table. A save is
not written to the audit ledger either, because the page saves on every change; the row's updated_at
says when it last changed. The size limit keeps one person from filling the database with one document.
"""
import json

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from ..db import get_db
from ..identity import User, current_user

router = APIRouter(tags=["prototype"])

MAX_BODY_BYTES = 1_000_000
MAX_DOCUMENTS = 500


class Document(BaseModel):
    body: dict


def _id(doc_id: str) -> str:
    doc_id = (doc_id or "").strip()
    if not 1 <= len(doc_id) <= 100:
        raise HTTPException(422, {"code": "PROTOTYPE_ID", "rule": "A document id is 1 to 100 characters."})
    return doc_id


@router.get("/prototype/estimates")
def list_documents(db=Depends(get_db), user: User = Depends(current_user)):
    rows = db.execute(
        "SELECT doc_id, body, created_at, updated_at FROM estimate.prototype_document "
        "WHERE owner_user_id = %s ORDER BY updated_at DESC, doc_id", (user.user_id,)).fetchall()
    return {"estimates": rows}


@router.put("/prototype/estimates/{doc_id}")
def save_document(doc_id: str, doc: Document, db=Depends(get_db), user: User = Depends(current_user)):
    doc_id = _id(doc_id)
    if len(json.dumps(doc.body)) > MAX_BODY_BYTES:
        raise HTTPException(413, {"code": "PROTOTYPE_TOO_LARGE",
                                  "rule": f"A prototype estimate is at most {MAX_BODY_BYTES:,} bytes of JSON."})
    held = db.execute(
        "SELECT count(*) AS n, bool_or(doc_id = %s) AS mine FROM estimate.prototype_document WHERE owner_user_id = %s",
        (doc_id, user.user_id)).fetchone()
    if held["n"] >= MAX_DOCUMENTS and not held["mine"]:
        raise HTTPException(409, {"code": "PROTOTYPE_FULL",
                                  "rule": f"You hold {MAX_DOCUMENTS} prototype estimates, the most one person may. Delete one first."})
    row = db.execute(
        "INSERT INTO estimate.prototype_document (owner_user_id, doc_id, body) VALUES (%s, %s, %s) "
        "ON CONFLICT (owner_user_id, doc_id) DO UPDATE SET body = EXCLUDED.body, updated_at = now() "
        "RETURNING doc_id, created_at, updated_at", (user.user_id, doc_id, Jsonb(doc.body))).fetchone()
    return row


@router.delete("/prototype/estimates/{doc_id}")
def delete_document(doc_id: str, db=Depends(get_db), user: User = Depends(current_user)):
    gone = db.execute(
        "DELETE FROM estimate.prototype_document WHERE owner_user_id = %s AND doc_id = %s RETURNING doc_id",
        (user.user_id, _id(doc_id))).fetchone()
    # missing is success: the goal is that it not be there, and a retried delete must not fail
    return {"doc_id": doc_id, "deleted": gone is not None}
