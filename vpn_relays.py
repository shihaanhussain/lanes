"""Read-only VPN Gate MS-SSTP directory. Only profiles() accesses the network."""
import hashlib
from html.parser import HTMLParser
from http.client import HTTPSConnection
import re
import threading
import time

_MAX_BYTES = 1024 * 1024
_MAX_ROWS = 150
_TTL = 15 * 60
_TIMEOUT = 12
_ENDPOINT = re.compile(r"(vpn[0-9]{1,60}\.opengw\.net):([1-9][0-9]{0,4})")
_COUNTRIES = frozenset("""
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT
JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN
MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY
QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR
TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
""".split())


class _Directory(HTMLParser):
    """Use only the flag, host and MS-SSTP cells. Never follow a link in the page."""
    def __init__(self):
        super().__init__()
        self.rows = {}
        self.cell = None
        self.cells = []
        self.code = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells, self.cell, self.code = [], None, ""
        elif tag == "td" and self.code is not None:
            self.cell = []
            self.cells.append(self.cell)
        elif tag == "img" and self.cell is not None and len(self.cells) == 1:
            flag = re.fullmatch(r"\.\./images/flags/([A-Z]{2})\.png", dict(attrs).get("src") or "")
            self.code = flag[1] if flag else ""

    def handle_data(self, data):
        if self.cell is not None and data.strip():
            self.cell.append(data.strip())

    def handle_endtag(self, tag):
        if tag in ("td", "tr"):
            self.cell = None
        if tag == "tr" and self.code is not None:
            if len(self.cells) >= 8 and self.code in _COUNTRIES and len(self.rows) < _MAX_ROWS:
                self._add(self.code, self.cells[1], self.cells[7])
            self.code = None

    def _add(self, code, hosts, sstp):
        if not hosts or len(sstp) < 3 or sstp[0] != "MS-SSTP" or sstp[-2] != "SSTP Hostname :":
            return
        name = sstp[-1]
        match = _ENDPOINT.fullmatch(name)
        if not match or match[1] != hosts[0] or int(match[2]) > 65535:
            return
        key = hashlib.sha256(("vpn-gate\0" + code + "\0" + name).encode("ascii")).hexdigest()
        self.rows.setdefault(name, dict(id=key, code=code, name=name))


def _download():
    # HTTPSConnection validates the certificate and never follows redirects.
    client = HTTPSConnection("www.vpngate.net", timeout=6)
    try:
        client.request("GET", "/en/", headers={"Accept": "text/html", "Accept-Encoding": "identity"})
        with client.getresponse() as response:
            if (response.status != 200 or response.headers.get_content_type() != "text/html"
                    or response.getheader("Content-Encoding", "identity").lower() != "identity"
                    or (response.length is not None and response.length > _MAX_BYTES)):
                raise ValueError
            data = bytearray()
            deadline = time.monotonic() + _TIMEOUT
            while time.monotonic() < deadline:
                part = response.read1(min(65536, _MAX_BYTES + 1 - len(data)))
                if not part:
                    if response.length:
                        raise ValueError
                    return data.decode("utf-8")
                data.extend(part)
                if len(data) > _MAX_BYTES:
                    raise ValueError
            raise TimeoutError
    finally:
        client.close()


_guard = threading.Lock()
_fetching = threading.Lock()
_refresh = threading.Lock()
_cache = {}
_expires = 0


def profiles():
    """Explicit refresh. Bound the caller's wait even if Windows DNS stalls."""
    if not _refresh.acquire(blocking=False):
        raise RuntimeError("A relay refresh is already in progress.")
    try:
        return _load()
    finally:
        _refresh.release()


def _load():
    global _cache, _expires
    if not _fetching.acquire(blocking=False):
        raise RuntimeError("A relay refresh is already in progress.")
    rows = []
    def fetch():
        try:
            page = _Directory()
            page.feed(_download())
            page.close()
            rows.extend(page.rows.values())
        except Exception:
            # No provider text or exception data should reach the web UI.
            return
        finally:
            _fetching.release()

    worker = threading.Thread(target=fetch, daemon=True, name="VPN relay list")
    try:
        worker.start()
    except RuntimeError:
        _fetching.release()
        raise RuntimeError("Could not start the relay refresh.") from None
    worker.join(_TIMEOUT)
    if worker.is_alive():
        raise RuntimeError("VPN Gate took too long to respond.")
    if not rows:
        raise RuntimeError("No usable VPN Gate SSTP list was received. Try again later.")
    with _guard:
        _cache = {r["id"]: r.copy() for r in rows}
        _expires = time.monotonic() + _TTL
    return rows


def resolve(id):
    """No HTTP requests, including on cache miss."""
    with _guard:
        if time.monotonic() >= _expires:
            _cache.clear()
        if isinstance(id, str) and len(id) == 64 and id in _cache:
            return _cache[id].copy()
    raise ValueError("Refresh the relay list and choose a current server.")
