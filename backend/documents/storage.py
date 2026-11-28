import datetime
from hashlib import sha256
import hmac
from pathlib import Path
import time
from urllib.parse import quote, urlencode, urlparse

import requests
from django.conf import settings

_S3_SESSION = requests.Session()


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), sha256).digest()


def _signing_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    return _sign(k_service, "aws4_request")


def _s3_config() -> tuple[str, str, str, str, str]:
    endpoint = settings.AWS_ENDPOINT_URL_S3.rstrip("/")
    bucket = settings.S3_BUCKET
    access_key = settings.AWS_ACCESS_KEY_ID
    secret_key = settings.AWS_SECRET_ACCESS_KEY
    region = getattr(settings, "AWS_REGION", "us-east-2") or "us-east-2"
    if not (endpoint and bucket and access_key and secret_key):
        raise RuntimeError("S3 storage credentials are not fully configured.")
    return endpoint, bucket, access_key, secret_key, region


def _s3_request(method: str, key: str, body: bytes = b"", content_type: str = "") -> requests.Response:
    endpoint, bucket, access_key, secret_key, region = _s3_config()
    parsed = urlparse(endpoint)
    host = parsed.netloc
    base_path = parsed.path.rstrip("/")
    encoded_key = quote(key.lstrip("/"), safe="/-_.~")
    canonical_uri = f"{base_path}/{bucket}/{encoded_key}"
    url = f"{parsed.scheme}://{host}{canonical_uri}"

    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = sha256(body).hexdigest()

    headers = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers["content-type"] = content_type

    signed_header_names = sorted(headers.keys())
    canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in signed_header_names)
    signed_headers_str = ";".join(signed_header_names)

    canonical_request = "\n".join(
        [
            method,
            canonical_uri,
            "",
            canonical_headers,
            signed_headers_str,
            payload_hash,
        ]
    )
    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signature = hmac.new(
        _signing_key(secret_key, date_stamp, region),
        string_to_sign.encode("utf-8"),
        sha256,
    ).hexdigest()

    req_headers = {
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "Authorization": (
            f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
            f"SignedHeaders={signed_headers_str}, Signature={signature}"
        ),
    }
    if content_type:
        req_headers["Content-Type"] = content_type

    last_exc = None
    for attempt in range(3):
        try:
            resp = _S3_SESSION.request(method, url, headers=req_headers, data=body or None, timeout=30)
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(1 + attempt)
    raise last_exc


def _s3_presigned_get(key: str, expires: int) -> str:
    endpoint, bucket, access_key, secret_key, region = _s3_config()
    parsed = urlparse(endpoint)
    host = parsed.netloc
    base_path = parsed.path.rstrip("/")
    encoded_key = quote(key.lstrip("/"), safe="/-_.~")
    canonical_uri = f"{base_path}/{bucket}/{encoded_key}"

    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    scope = f"{date_stamp}/{region}/s3/aws4_request"

    query_params = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{access_key}/{scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(expires),
        "X-Amz-SignedHeaders": "host",
    }
    canonical_querystring = urlencode(sorted(query_params.items()), quote_via=quote)
    canonical_request = "\n".join(
        [
            "GET",
            canonical_uri,
            canonical_querystring,
            f"host:{host}\n",
            "host",
            "UNSIGNED-PAYLOAD",
        ]
    )
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signature = hmac.new(
        _signing_key(secret_key, date_stamp, region),
        string_to_sign.encode("utf-8"),
        sha256,
    ).hexdigest()

    return f"{parsed.scheme}://{host}{canonical_uri}?{canonical_querystring}&X-Amz-Signature={signature}"


def _local_path(key: str) -> Path:
    root = Path(settings.MEDIA_ROOT).resolve()
    target = (root / key).resolve()
    if not str(target).startswith(str(root)):
        raise ValueError("Invalid storage key path.")
    return target


def put(key: str, file_bytes: bytes, content_type: str) -> None:
    """Store object bytes under the given key."""
    backend = getattr(settings, "STORAGE_BACKEND", "local").lower()
    if backend == "s3":
        _s3_request("PUT", key, body=file_bytes, content_type=content_type)
        return

    path = _local_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(file_bytes)


def get(key: str) -> bytes:
    """Fetch raw bytes for the given storage key."""
    backend = getattr(settings, "STORAGE_BACKEND", "local").lower()
    if backend == "s3":
        return _s3_request("GET", key).content

    path = _local_path(key)
    return path.read_bytes()


def signed_url(key: str, expires: int = 300) -> str:
    """Return a short-lived URL to read the object."""
    backend = getattr(settings, "STORAGE_BACKEND", "local").lower()
    if backend == "s3":
        return _s3_presigned_get(key, expires=expires)

    media_url = settings.MEDIA_URL.rstrip("/")
    return f"{media_url}/{key}"


def delete(key: str) -> None:
    """Delete an object from storage."""
    backend = getattr(settings, "STORAGE_BACKEND", "local").lower()
    if backend == "s3":
        _s3_request("DELETE", key)
        return

    path = _local_path(key)
    if path.exists():
        path.unlink()
