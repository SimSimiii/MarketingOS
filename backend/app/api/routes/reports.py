"""Exports are authenticated reads of stored analyses, with no paid side effects."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response

from app.api.deps import PrincipalDep, SessionDep
from app.models.brand_report import BrandReport
from app.reports import service
from app.reports.builder import ReportBuilder
from app.repositories.brand_repository import BrandRepository
from app.schemas.report import BrandReportRead, ReportAvailability, ReportOptions

router = APIRouter(prefix="/brands/{brand_id}/reports", tags=["reports"])


def brand_for(session, principal, brand_id):
    brand = BrandRepository(session, principal).get(brand_id)
    if brand is None:
        raise HTTPException(404, "Brand not found")
    return brand


@router.get("/options", response_model=ReportAvailability)
def availability(brand_id: UUID, session: SessionDep, principal: PrincipalDep,
                 audience: str | None = Query(default=None, max_length=300)):
    brand = brand_for(session, principal, brand_id)
    try:
        return ReportBuilder(session, brand).availability(audience)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("", response_model=BrandReportRead, status_code=201)
def create_report(brand_id: UUID, options: ReportOptions, session: SessionDep, principal: PrincipalDep):
    brand = brand_for(session, principal, brand_id)
    try:
        return service.describe(service.create(session, ReportBuilder(session, brand), options))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("", response_model=list[BrandReportRead])
def history(brand_id: UUID, session: SessionDep, principal: PrincipalDep,
            limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    brand_for(session, principal, brand_id)
    return [service.describe(row) for row in service.list_reports(session, brand_id, limit=limit, offset=offset)]


@router.get("/{report_id}/download")
def download_report(brand_id: UUID, report_id: UUID, session: SessionDep, principal: PrincipalDep,
                    format: Literal["pdf", "md"] = "pdf"):
    brand_for(session, principal, brand_id)
    row = session.get(BrandReport, report_id)
    if row is None or row.brand_id != brand_id:
        raise HTTPException(404, "Report not found")
    content, content_type = service.download(row, format)
    return Response(content=content, media_type=content_type, headers={
        "Content-Disposition": f'attachment; filename="commercial-report-{report_id}.{format}"',
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })
