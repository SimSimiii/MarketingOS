"""Optional private S3 cache. Snapshots remain reproducible if files expire."""

from botocore.exceptions import ClientError

from app.core.config import get_settings
from app.models.brand_report import BrandReport


def key(report: BrandReport, format: str) -> str:
    return f"reports/{report.brand_id}/{report.id}/{report.fingerprint}.{format}"


def client():
    import boto3
    from botocore.config import Config

    # Cache access must leave room for a cold database resume inside the HTTP
    # deadline. A miss or outage falls back to local snapshot rendering.
    return boto3.client("s3", config=Config(connect_timeout=1, read_timeout=2,
                                           retries={"total_max_attempts": 1}))


def read(report: BrandReport, format: str) -> bytes | None:
    bucket = get_settings().report_bucket
    if not bucket:
        return None
    try:
        response = client().get_object(Bucket=bucket, Key=key(report, format))
        with response["Body"] as body:
            return body.read()
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"NoSuchKey", "404"}:
            return None
        raise


def write(report: BrandReport, format: str, content: bytes, content_type: str) -> None:
    bucket = get_settings().report_bucket
    if bucket:
        client().put_object(Bucket=bucket, Key=key(report, format), Body=content,
                            ContentType=content_type, ServerSideEncryption="AES256")
