"""HTTPS-only requests, including redirect targets, for update checks and downloads."""
import json
from urllib.request import Request, HTTPRedirectHandler, build_opener

from . import __version__
from .core import validate_url

MAX_JSON = 2 * 1024 * 1024


def secure_url(url):
    url = validate_url(url)
    if not url.lower().startswith('https://'):
        raise ValueError('A conexão precisa usar HTTPS.')
    return url


class HTTPSRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        secure_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def urlopen(url, timeout=20):
    request = Request(secure_url(url), headers={'User-Agent': 'Grabby/' + __version__})
    return build_opener(HTTPSRedirect()).open(request, timeout=timeout)


def latest_release(repository):
    """Latest published GitHub release (no account or token involved)."""
    with urlopen(f'https://api.github.com/repos/{repository}/releases/latest') as response:
        release = json.loads(response.read(MAX_JSON))
    if not isinstance(release, dict) or not isinstance(release.get('tag_name'), str):
        raise ValueError('Resposta inesperada do GitHub.')
    return release
