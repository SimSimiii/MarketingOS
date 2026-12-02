"""Version of the public-web extraction recipe, independent of model choices."""

WEB_EXTRACTION_VERSION = 2


def current_web_extraction(metadata: dict | None) -> bool:
    return (metadata or {}).get("web_extraction_version") == WEB_EXTRACTION_VERSION
