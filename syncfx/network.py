"""Bounded, serial HTTPS requests for the recipe site and its image CDN."""
import re
import sys
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from .images import valid_url

BASE = 'https://fujixweekly.com/'
CDN = 'https://i0.wp.com/'
AGENT = 'FilmShelf/1.5 (+https://github.com/sky163zy/FilmShelf)'
POST = re.compile(r'https://fujixweekly\.com/\d{4}/\d{2}/\d{2}/[a-z0-9-]{1,320}/')
MAP = re.compile(r'https://fujixweekly\.com/sitemap(?:-index)?(?:-\d{1,4})?\.xml')
SECTION = re.compile(r'https://fujixweekly\.com/(?:[a-z0-9-]{1,100}-)?recipes/')
IMAGE_LIMIT = 16_000_000
PAGE_LIMIT = 6_000_000


class Cancelled(Exception):
    pass


class Unavailable(Exception):
    pass


class Paused(Exception):
    """Stop the whole run on rate limiting or a repeated transport failure."""


def transport(url, limit, check):
    if sys.platform == 'darwin':
        import subprocess
        # Use the OS trust store. No .curlrc, redirects, cookies or credentials.
        args = ['/usr/bin/curl', '-q', '--proto', '=https', '--silent', '--show-error',
                '--connect-timeout', '10', '--max-time', '32', '--max-filesize', str(limit),
                '-A', AGENT, '-w', '%{http_code}', '--url', url]
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            try:
                while True:
                    try:
                        body = proc.communicate(timeout=.25)[0]
                        break
                    except subprocess.TimeoutExpired:
                        check()
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
            if proc.returncode or len(body) < 3:
                raise Unavailable()
            return int(body[-3:]), body[:-3]
    from urllib.request import build_opener, HTTPRedirectHandler, Request
    from urllib.error import HTTPError
    from http.client import HTTPException

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    try:
        req = Request(url, headers={'User-Agent': AGENT})
        with build_opener(NoRedirect).open(req, timeout=16) as resp:
            size = 0
            chunks = []
            end = time.monotonic()+38
            while size <= limit:
                check()
                if time.monotonic() > end:
                    raise Unavailable()
                chunk = resp.read(65536)
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            return resp.status, b''.join(chunks)
    except HTTPError as exc:
        exc.close()
        return exc.code, b''
    except (OSError, HTTPException) as exc:
        raise Unavailable() from exc


class Client:
    def __init__(self, cancelled):
        self.cancelled = cancelled
        self.robots = {}
        self.delay = .70
        self.next_request = 0
        self.failures = 0

    def check(self):
        if self.cancelled():
            raise Cancelled()

    def _get(self, url, limit):
        while True:
            self.check()
            wait = self.next_request - time.monotonic()
            if wait <= 0:
                break
            time.sleep(min(wait, .15))
        self.next_request = time.monotonic() + self.delay
        try:
            code, data = transport(url, limit, self.check)
            if code in (429, 503):
                raise Paused()
            if code >= 500:
                raise Unavailable()
        except (Unavailable, OSError, ValueError) as exc:
            self.failures += 1
            if self.failures >= 4:
                raise Paused() from exc
            raise Unavailable() from exc
        self.failures = 0
        if code != 200 or not data or len(data) > limit:
            raise Unavailable()
        return data

    def get(self, url):
        image = valid_url(url)
        if not (image or POST.fullmatch(url) or MAP.fullmatch(url) or SECTION.fullmatch(url)):
            raise Unavailable()
        host = urlsplit(url).netloc
        if host not in ('fujixweekly.com', 'i0.wp.com'):
            raise Unavailable()
        if host not in self.robots:
            self.robots[host] = None
            policy = RobotFileParser()
            data = self._get((BASE if host == 'fujixweekly.com' else CDN)+'robots.txt', 512_000)
            policy.parse(data.decode('utf-8', 'replace').splitlines())
            self.delay = max(self.delay, policy.crawl_delay(AGENT) or 0)
            self.robots[host] = policy
        policy = self.robots[host]
        if not policy or not policy.can_fetch(AGENT, url):
            raise Unavailable()
        return self._get(url, IMAGE_LIMIT if image else PAGE_LIMIT)

    def page(self, url):
        try:
            return self.get(url).decode('utf-8')
        except UnicodeError as exc:
            raise Unavailable() from exc
