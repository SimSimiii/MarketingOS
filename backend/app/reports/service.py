"""Snapshot persistence and deterministic, bounded export generation."""

import hashlib
import json

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.models.brand_report import BrandReport
from app.reports import render, storage
from app.reports.builder import ReportBuilder
from app.schemas.report import BrandReportRead, ReportData, ReportOptions


def describe(row: BrandReport) -> BrandReportRead:
    data = ReportData.model_validate(row.payload)
    return BrandReportRead(id=row.id, brand_id=row.brand_id, brand_name=data.brand_name,
        created_at=row.created_at, options=data.options, section_titles=[s.title for s in data.sections])


def create(session: Session, builder: ReportBuilder, options: ReportOptions) -> BrandReport:
    data = builder.build(options)
    identity = data.model_dump(mode="json", exclude={"generated_at"})
    identity["brand_id"] = str(builder.brand.id)
    fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    existing = session.exec(select(BrandReport).where(BrandReport.fingerprint == fingerprint)).first()
    if existing is not None:
        return existing
    row = BrandReport(brand_id=builder.brand.id, fingerprint=fingerprint, payload=data.model_dump(mode="json"),
                      created_at=data.generated_at)
    # Validate pagination before creating a durable history entry. This is local
    # rendering, not a model job, and must never reserve credits or a run quota.
    content = render.pdf(data)
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.exec(select(BrandReport).where(BrandReport.fingerprint == fingerprint)).first()
        if existing is None:
            raise
        return existing
    session.refresh(row)
    # An unavailable cache does not destroy the persisted report. Downloads can
    # regenerate from its immutable snapshot without touching current analyses.
    cache_write(row, "pdf", content, "application/pdf")
    return row


def list_reports(session: Session, brand_id, *, limit=25, offset=0):
    return session.exec(select(BrandReport).where(BrandReport.brand_id == brand_id)
                        .order_by(col(BrandReport.created_at).desc()).offset(offset).limit(limit)).all()


def cache_write(row, format, content, content_type):
    from logging import getLogger

    from botocore.exceptions import BotoCoreError, ClientError
    try:
        storage.write(row, format, content, content_type)
    except (BotoCoreError, ClientError):
        getLogger(__name__).warning("Report cache write failed; snapshot retained", exc_info=True)


def download(row: BrandReport, format: str) -> tuple[bytes, str]:
    from logging import getLogger

    from botocore.exceptions import BotoCoreError, ClientError
    try:
        cached = storage.read(row, format)
    except (BotoCoreError, ClientError):
        getLogger(__name__).warning("Report cache unavailable; rendering saved snapshot", exc_info=True)
        cached = None
    content_type = "application/pdf" if format == "pdf" else "text/markdown; charset=utf-8"
    if cached is not None:
        return cached, content_type
    data = ReportData.model_validate(row.payload)
    content = render.pdf(data) if format == "pdf" else render.markdown(data)
    cache_write(row, format, content, content_type)
    return content, content_type
