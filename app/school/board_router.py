"""School: BISE / FBISE board results for classes 9 to 12 (the exam office and administrators)."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field

from app.auth.permissions import Permissions
from app.core.database import get_db
from app.core.dependencies import CurrentUser, require_permission
from app.school.board import EXAMS, GRADES, PASS_PCT, BoardResultsService

router = APIRouter(prefix="/school/board-results", tags=["school"])
office = require_permission(Permissions.RESULT_APPROVE)
Exam = Literal["SSC1", "SSC2", "HSSC1", "HSSC2"]


class SubjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    obtained: int | None = Field(default=None, ge=0, le=2000)        # None = absent
    max: int = Field(ge=1, le=2000)


class BoardResultIn(BaseModel):
    student_id: uuid.UUID
    exam: Exam
    year: int = Field(ge=2000, le=2100)
    board: str = Field(default="", max_length=80)
    board_roll_no: str = Field(default="", max_length=30)
    subjects: list[SubjectIn] = Field(min_length=1, max_length=20)
    remarks: str = Field(default="", max_length=200)


@router.get("/rules", summary="The exams, the 33% pass mark and the grades")
async def rules(user: CurrentUser = Depends(office)) -> dict:
    return {"exams": [{"code": k, "label": v[0], "class": v[1]} for k, v in EXAMS.items()], "pass_pct": PASS_PCT,
            "grades": [{"from": f, "grade": g} for f, g in GRADES]}


@router.get("", summary="One exam's results for a year, with the school's summary (pass %, grades, subjects, toppers)")
async def list_results(exam: Exam, year: int = Query(ge=2000, le=2100), program_id: uuid.UUID | None = None,
                       db=Depends(get_db), user: CurrentUser = Depends(office)) -> dict:
    return await BoardResultsService(db).list(exam=exam, year=year, program_id=program_id)


@router.get("/students/{student_id}", summary="One student's board results")
async def student_results(student_id: uuid.UUID, db=Depends(get_db), user: CurrentUser = Depends(office)) -> list[dict]:
    return await BoardResultsService(db).for_student(student_id)


@router.put("", summary="Enter or correct one student's result for an exam (by hand)")
async def save_result(body: BoardResultIn, db=Depends(get_db), user: CurrentUser = Depends(office)) -> dict:
    return await BoardResultsService(db).save(student_id=body.student_id, exam=body.exam, year=body.year, board=body.board,
                                              board_roll_no=body.board_roll_no, subjects=[s.model_dump() for s in body.subjects],
                                              remarks=body.remarks, actor_id=user.id)


@router.delete("/{result_id}", status_code=204, summary="Remove a result entered by mistake")
async def delete_result(result_id: uuid.UUID, db=Depends(get_db), user: CurrentUser = Depends(office)) -> None:
    await BoardResultsService(db).delete(result_id, user.id)


@router.post("/upload", summary="Check (save=false) or save (save=true) a board result file (CSV): all lines must be right to save")
async def upload(file: UploadFile = File(...), exam: Exam = Form(...), year: int = Form(ge=2000, le=2100), board: str = Form("", max_length=80),
                 save: bool = Form(False), db=Depends(get_db), user: CurrentUser = Depends(office)) -> dict:
    content = await file.read(2 * 1024 * 1024 + 1)
    return await BoardResultsService(db).upload(content=content, exam=exam, year=year, board=board, actor_id=user.id, save=save)
