"""File storage: Cloudflare R2 (S3-compatible) in deployed environments, local disk in dev."""

import asyncio
from functools import lru_cache
from typing import TYPE_CHECKING

import boto3

from app.core.config import get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


@lru_cache
def _r2_client() -> "S3Client":
    s = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=f"https://{s.r2_account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=s.r2_access_key_id,
        aws_secret_access_key=s.r2_secret_access_key,
        region_name="auto",
    )


async def put_object(key: str, data: bytes, content_type: str) -> str:
    """Store `data` under `key` and return a public URL for it."""
    s = get_settings()
    if s.r2_enabled:
        await asyncio.to_thread(
            _r2_client().put_object,
            Bucket=s.r2_bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return f"{s.r2_public_url.rstrip('/')}/{key}"

    path = s.media_dir / key
    path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(path.write_bytes, data)
    return f"/media/{key}"
