"""Import a public HTML page into a local, self-contained source document."""

import http.client
import ipaddress
import shutil
import socket
import time
from urllib.parse import urljoin, urlparse
from lxml import html

from . import catalog, store


def open_public_socket(addresses, timeout):
    deadline = time.monotonic() + timeout
    last_error = OSError("Unable to connect to the web page.")
    for family, kind, protocol, _, address in addresses:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sock = socket.socket(family, kind, protocol)
        try:
            sock.settimeout(min(remaining, 4))
            sock.connect(address)
            sock.settimeout(timeout)
            return sock
        except OSError as error:
            sock.close()
            last_error = error
    raise last_error


def fetch_page(url):
    for _ in range(6):
        u = urlparse(url)
        if (
            u.scheme not in ("http", "https")
            or not u.hostname
            or u.username
            or u.password
            or u.port not in (None, 80, 443)
        ):
            raise ValueError("Enter a public HTTP or HTTPS web page.")
        port = u.port or (443 if u.scheme == "https" else 80)
        addresses = socket.getaddrinfo(u.hostname, port, type=socket.SOCK_STREAM)
        ips = [ipaddress.ip_address(a[4][0]) for a in addresses]
        if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
            raise ValueError("Choose a publicly accessible web page.")
        # Connect to the verified address while maintaining TLS hostname verification.
        conn = (
            http.client.HTTPSConnection
            if u.scheme == "https"
            else http.client.HTTPConnection
        )(u.hostname, port, timeout=15)
        conn._create_connection = (
            lambda addr, timeout, source_address: open_public_socket(addresses, timeout)
        )
        try:
            conn.request(
                "GET",
                (u.path or "/") + ("?" + u.query if u.query else ""),
                headers={"User-Agent": "MultThaeVerter/1.0", "Accept": "text/html"},
            )
            res = conn.getresponse()
            if res.status in (301, 302, 303, 307, 308):
                location = res.getheader("Location")
                if not location:
                    raise ValueError("The web page returned an incomplete redirect.")
                url = urljoin(url, location)
                continue
            if (
                res.status != 200
                or "html" not in (res.getheader("Content-Type") or "").lower()
            ):
                raise ValueError("The address did not return an HTML page.")
            data = res.read(5_000_001)
            if len(data) > 5_000_000:
                raise ValueError("The HTML document exceeds 5 MB.")
            return data
        finally:
            conn.close()
    raise ValueError("The web page redirected too many times.")


def import_webpage(url):
    doc = html.fromstring(fetch_page(url))
    for el in doc.xpath(
        "//script|//style|//iframe|//img|//object|//embed|//link|//base|//svg|//form|//meta"
    ):
        el.drop_tree()
    for el in doc.iter():
        if hasattr(el, "attrib"):
            for key in list(el.attrib):
                if key not in ("colspan", "rowspan"):
                    del el.attrib[key]
    title = " ".join(doc.xpath("//title/text()")).strip() or "Web page"
    meta = {
        "id": store.uid(),
        "name": title[:100].replace("/", "-") + ".html",
        "ext": "html",
        "family": "Documents",
        "outputs": catalog.outputs("html"),
    }
    path = store.source_path(meta)
    path.parent.mkdir()
    try:
        path.write_bytes(
            html.tostring(
                doc, encoding="utf-8", method="html", include_meta_content_type=True
            )
        )
        meta["size"] = path.stat().st_size
        return store.save_source(meta)
    except Exception:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise
