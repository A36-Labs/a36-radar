"""Small HTTPS boundary shared by feeds and fixed service endpoints."""
import ipaddress
import json
import re
import socket
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import urllib3


def checked_url(url):
    if len(url) > 1500 or re.search(r'[\s\x00-\x1f\x7f\\<>"\u202e]', url):
        raise ValueError
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.netloc.lower() != host
            or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", host)
            or host.endswith((".local", ".internal", ".localhost", ".home.arpa"))):
        raise ValueError
    return parts


def request(url, headers=None, payload=None, limit=1_500_000, *, raw_json=None):
    if raw_json is not None and (payload is not None or type(raw_json) is not bytes
                                 or not 0 < len(raw_json) <= 524288):
        raise ValueError
    parts = checked_url(url)
    host = parts.hostname
    addresses = [ipaddress.ip_address(row[4][0])
                 for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved
                            for ip in addresses):
        raise ValueError
    # Connect to the validated address, retaining the publisher's TLS identity.
    ip = min(addresses, key=lambda address: address.version)
    pool = urllib3.HTTPSConnectionPool(str(ip), server_hostname=host,
                                      assert_hostname=host, cert_reqs="CERT_REQUIRED")
    fields = {"Host": host, "Accept-Encoding": "identity", **(headers or {})}
    body = None
    if payload is not None:
        fields["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
        limit = 65536
    elif raw_json is not None:
        fields["Content-Type"] = "application/json"
        body = raw_json
    target = parts.path or "/"
    if parts.query:
        target += "?" + parts.query
    start = time.monotonic()
    try:
        response = pool.urlopen("POST" if body else "GET", target,
                                headers=fields, body=body, retries=False, redirect=False,
                                timeout=urllib3.Timeout(connect=4, read=6),
                                preload_content=False, decode_content=False)
        try:
            if 300 <= response.status < 400 and response.status != 304:
                raise ValueError
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError
            data = bytearray()
            while chunk := response.read1(16384):
                data.extend(chunk)
                if len(data) > limit or time.monotonic() - start > 15:
                    raise ValueError
            return response.status, response.headers, bytes(data)
        finally:
            response.close()
    finally:
        pool.close()


def retry_after(headers, now):
    value = headers.get("Retry-After", "")
    try:
        return max(0, int(value) if value.isdigit()
                   else parsedate_to_datetime(value).timestamp() - now)
    except (TypeError, ValueError, OverflowError, OSError):
        return 0
