"""NOVA Multi-Website Search Engine - Phase 1."""

import requests
import socket
import ipaddress
import urllib3
from html.parser import HTMLParser
from urllib.parse import urlparse, parse_qs
from urllib.parse import unquote, urljoin


VERSION = "0.1.0"

SEARCH_URL = "https://html.duckduckgo.com/html/"

USER_AGENT = "Mozilla/5.0 NOVA/1.0"


class SearchResultParser(HTMLParser):
    """DuckDuckGo HTML results ko parse karta hai."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results = []
        self.current = None
        self.depth = 0
        self.capture = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()

        if tag == "div":
            if self.current is None and "result" in classes:
                self.current = {
                    "title": "",
                    "link": "",
                    "description": ""
                }
                self.depth = 1

            elif self.current is not None:
                self.depth += 1

        if self.current is not None and tag == "a":
            if "result__a" in classes:
                self.current["link"] = attrs.get("href", "")
                self.capture = "title"

            elif "result__snippet" in classes:
                self.capture = "description"

    def handle_data(self, data):
        if self.current is not None and self.capture:
            self.current[self.capture] += data

    def handle_endtag(self, tag):
        if tag == "a":
            self.capture = None

        if tag == "div" and self.current is not None:
            self.depth -= 1

            if self.depth <= 0:
                if self.current["link"]:
                    self.results.append(self.current)

                self.current = None
                self.depth = 0


def _get_real_url(link):
    """DuckDuckGo redirect se asli website URL nikalta hai."""

    if not isinstance(link, str) or not link:
        return None

    full_url = urljoin("https://duckduckgo.com/", link)
    parsed = urlparse(full_url)

    if parsed.netloc.endswith("duckduckgo.com"):
        target = parse_qs(parsed.query).get("uddg", [None])[0]

        if not target:
            return None

        link = unquote(target)

    parsed = urlparse(link)

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None

    return link


def search_web(query, max_results=10, timeout=15):
    """
    DuckDuckGo par web search karta hai.

    Result mein title, URL aur description milte hain.
    """

    if not isinstance(query, str):
        return None

    query = query.strip()

    if not query or len(query) > 300:
        return None

    try:
        max_results = max(1, min(int(max_results), 10))
        timeout = max(3, min(float(timeout), 30))

        response = requests.get(
            SEARCH_URL,
            params={"q": query},
            headers={"User-Agent": USER_AGENT},
            timeout=timeout
        )

        if response.status_code < 200 or response.status_code >= 400:
            http_status = response.status_code
            reasons = {
                401: "authentication_required",
                403: "access_forbidden",
                404: "search_endpoint_not_found",
                408: "request_timeout",
                429: "rate_limited",
            }
            if 500 <= http_status <= 599:
                reason = "server_error"
            else:
                reason = reasons.get(http_status, "http_error")

            return {
                "query": query,
                "source": "DuckDuckGo",
                "status": "http_error",
                "http_status": http_status,
                "reason": reason,
                "count": 0,
                "results": [],
            }

        if "text/html" not in response.headers.get("Content-Type", ""):
            return None

        parser = SearchResultParser()
        parser.feed(response.text)

        results = []
        seen_urls = set()

        for item in parser.results:
            real_url = _get_real_url(item["link"])

            if not real_url or real_url in seen_urls:
                continue

            seen_urls.add(real_url)

            results.append({
                "title": item["title"].strip(),
                "url": real_url,
                "description": item["description"].strip(),
                "domain": urlparse(real_url).netloc
            })

            if len(results) >= max_results:
                break

        return {
            "query": query,
            "source": "DuckDuckGo",
            "status": "success" if results else "no_results",
            "count": len(results),
            "results": results
        }

    except (requests.RequestException, ValueError, TypeError):
        return None


def get_info():
    return {
        "name": "NOVA Multi-Website Search",
        "version": VERSION,
        "search_engine": "DuckDuckGo",
        "max_results": 10
    }


class WebPageParser(HTMLParser):
    """HTML page se title aur readable text nikalta hai."""

    SKIP_TAGS = {
        "script", "style", "nav", "footer", "header",
        "aside", "form", "noscript", "svg"
    }

    BLOCK_TAGS = {
        "p", "div", "section", "article", "main",
        "h1", "h2", "h3", "h4", "li", "br"
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.text = []
        self.in_title = False
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
        elif tag == "title":
            self.in_title = True
        elif tag in self.BLOCK_TAGS and not self.skip_depth:
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "title":
            self.in_title = False
        elif tag in self.BLOCK_TAGS and not self.skip_depth:
            self.text.append("\n")

    def handle_data(self, data):
        value = data.strip()

        if not value:
            return

        if self.in_title:
            self.title += value + " "
        elif not self.skip_depth:
            self.text.append(value)




class PinnedHTTPConnection(urllib3.connection.HTTPConnection):
    """Checked IP se HTTP connection banata hai."""

    def __init__(self, host, port=None, pinned_ip=None, **kwargs):
        self._nova_pinned_ip = pinned_ip
        if not pinned_ip:
            raise ValueError("Pinned IP is required")
        super().__init__(host, port, **kwargs)

    def _new_conn(self):
        return urllib3.connection.connection.create_connection(
            (self._nova_pinned_ip, self.port),
            self.timeout,
            source_address=self.source_address,
            socket_options=self.socket_options,
        )


class PinnedHTTPSConnection(urllib3.connection.HTTPSConnection):
    """Checked IP se HTTPS; asli domain ka TLS verification barkarar."""

    def __init__(self, host, port=None, pinned_ip=None, **kwargs):
        self._nova_pinned_ip = pinned_ip
        if not pinned_ip:
            raise ValueError("Pinned IP is required")
        super().__init__(host, port, **kwargs)

    def _new_conn(self):
        return urllib3.connection.connection.create_connection(
            (self._nova_pinned_ip, self.port),
            self.timeout,
            source_address=self.source_address,
            socket_options=self.socket_options,
        )


class PinnedHTTPPool(urllib3.HTTPConnectionPool):
    ConnectionCls = PinnedHTTPConnection


class PinnedHTTPSPool(urllib3.HTTPSConnectionPool):
    ConnectionCls = PinnedHTTPSConnection


def _resolve_public_ips(hostname, port):
    """DNS ke sabhi IP check karta hai; ek bhi private ho to mana karta hai."""
    if not isinstance(hostname, str) or not hostname:
        return None

    hostname = hostname.rstrip(".").lower()
    if hostname in ("localhost", "localhost.localdomain") or hostname.endswith(".local"):
        return None

    try:
        records = socket.getaddrinfo(
            hostname, port, type=socket.SOCK_STREAM
        )
        addresses = {record[4][0].split("%")[0] for record in records}

        if not addresses:
            return None

        parsed = [ipaddress.ip_address(address) for address in addresses]
        if not all(address.is_global for address in parsed):
            return None

        return sorted(addresses)

    except (socket.gaierror, ValueError, OSError, TypeError):
        return None


def _is_safe_public_host(hostname):
    """Purane helper ke saath compatibility."""
    return bool(_resolve_public_ips(hostname, 443))


def read_webpage(url, timeout=15, max_chars=12000):
    """Pinned IP, verified TLS aur safe redirects ke saath webpage padhta hai."""
    if not isinstance(url, str):
        return None

    url = url.strip()
    if not url or len(url) > 2048:
        return None

    response = None
    pool = None

    try:
        timeout = max(3, min(float(timeout), 30))
        max_chars = max(500, min(int(max_chars), 30000))
        current_url = url
        original_scheme = urlparse(url).scheme.lower()

        for redirect_count in range(6):
            parsed = urlparse(current_url)
            scheme = parsed.scheme.lower()

            if scheme not in ("http", "https"):
                return None

            if original_scheme == "https" and scheme != "https":
                return None

            if not parsed.hostname or parsed.username or parsed.password:
                return None

            hostname = parsed.hostname.rstrip(".").lower()
            port = parsed.port or (443 if scheme == "https" else 80)

            public_ips = _resolve_public_ips(hostname, port)
            if not public_ips:
                return None

            pinned_ip = public_ips[0]
            pool_timeout = urllib3.util.Timeout(
                connect=timeout,
                read=timeout
            )

            if scheme == "https":
                pool = PinnedHTTPSPool(
                    hostname,
                    port=port,
                    pinned_ip=pinned_ip,
                    timeout=pool_timeout,
                    maxsize=1,
                    block=True,
                    cert_reqs="CERT_REQUIRED",
                    ca_certs=requests.certs.where(),
                    assert_hostname=hostname,
                )
            else:
                pool = PinnedHTTPPool(
                    hostname,
                    port=port,
                    pinned_ip=pinned_ip,
                    timeout=pool_timeout,
                    maxsize=1,
                    block=True,
                )

            target = parsed.path or "/"
            if parsed.query:
                target += "?" + parsed.query

            response = pool.urlopen(
                "GET",
                target,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Encoding": "gzip, deflate",
                    "Connection": "close",
                },
                redirect=False,
                retries=False,
                preload_content=False,
            )

            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                response.close()
                response = None
                pool.close()
                pool = None

                if not location or redirect_count >= 5:
                    return None

                current_url = urljoin(current_url, location)
                continue

            if response.status < 200 or response.status >= 400:
                http_status = response.status
                reasons = {
                    401: "authentication_required",
                    403: "access_forbidden",
                    404: "page_not_found",
                    408: "request_timeout",
                    429: "rate_limited",
                }
                if 500 <= http_status <= 599:
                    reason = "server_error"
                else:
                    reason = reasons.get(http_status, "http_error")

                return {
                    "url": current_url,
                    "title": "",
                    "text": "",
                    "status": "http_error",
                    "http_status": http_status,
                    "reason": reason,
                    "content_type": response.headers.get("Content-Type", "").lower(),
                }

            content_type = response.headers.get("Content-Type", "").lower()

            if (
                "text/html" not in content_type
                and "application/xhtml+xml" not in content_type
            ):
                return {
                    "url": current_url,
                    "title": "",
                    "text": "",
                    "status": "unsupported_content",
                    "content_type": content_type,
                }

            chunks = []
            total_size = 0
            truncated = False

            for chunk in response.stream(amt=16384, decode_content=True):
                if not chunk:
                    continue

                remaining = 1024 * 1024 - total_size

                if len(chunk) > remaining:
                    if remaining > 0:
                        chunks.append(chunk[:remaining])
                        total_size += remaining
                    truncated = True
                    break

                chunks.append(chunk)
                total_size += len(chunk)

            raw_data = b"".join(chunks)
            encoding = (
                requests.utils.get_encoding_from_headers(
                    dict(response.headers)
                ) or "utf-8"
            )
            html = raw_data.decode(encoding, errors="replace")

            parser = WebPageParser()
            parser.feed(html)
            page_text = " ".join(" ".join(parser.text).split())

            return {
                "url": current_url,
                "title": parser.title.strip(),
                "text": page_text[:max_chars],
                "status": "success" if page_text else "empty_page",
                "content_type": content_type,
                "truncated": truncated,
            }

        return None

    except (
        urllib3.exceptions.HTTPError,
        requests.RequestException,
        ValueError,
        TypeError,
        OSError,
    ):
        return None

    finally:
        if response is not None:
            response.close()
        if pool is not None:
            pool.close()
