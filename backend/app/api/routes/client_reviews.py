from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response

from app.api.deps import SessionDep
from app.models.email_client_review import EmailClientReview
from app.schemas.email_client_review import ClientReviewRead, ClientReviewSubmit
from app.services import client_review

router = APIRouter(prefix="/client-review", tags=["client review"])


def _review(
    session: SessionDep, response: Response, authorization: Annotated[str, Header()] = "",
) -> EmailClientReview:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    scheme, _, token = authorization.partition(" ")
    return client_review.access(session, token if scheme.lower() == "bearer" else "")


ReviewDep = Annotated[EmailClientReview, Depends(_review)]


@router.get("", response_model=ClientReviewRead)
def get_review(review: ReviewDep) -> ClientReviewRead:
    return client_review.read(review)


@router.post("", response_model=ClientReviewRead)
def submit_review(
    review: ReviewDep, data: ClientReviewSubmit, session: SessionDep,
) -> ClientReviewRead:
    return client_review.submit(session, review, data)
