import csv
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from ddgs import DDGS
from fastmcp import FastMCP

mcp = FastMCP("proxmox-lead-finder")

# --- 10 Free Search Engines (zero API keys) ---
DDGS_ENGINES = [
    "google",
    "bing",
    "brave",
    "duckduckgo",
    "yahoo",
    "yandex",
    "mojeek",
    "startpage",
]
DIRECT_ENGINES = ["ecosia", "searxng"]
ALL_ENGINES = DDGS_ENGINES + DIRECT_ENGINES

PUBLIC_SEARXNG_INSTANCES = [
    "https://searx.be",
    "https://priv.au",
    "https://search.ononoki.org",
    "https://searx.tiekoetter.com",
]

COUNTRY_REGIONS = {
    "USA": "us-en",
    "UK": "uk-en",
    "Canada": "ca-en",
    "Pakistan": "pk-en",
}

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,24}\b")
OBFUSCATED_EMAIL_RE = re.compile(
    r"\b([a-zA-Z0-9._%+\-]+)\s*(?:\[at\]|\(at\)|\s+at\s+)\s*"
    r"([a-zA-Z0-9.\-]+)\s*(?:\[dot\]|\(dot\)|\s+dot\s+)\s*([a-zA-Z]{2,12})\b",
    re.IGNORECASE,
)
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.\-]?)?(?:\(?\d{3}\)?[\s.\-]?)\d{3}[\s.\-]?\d{4}")
BUDGET_RE = re.compile(
    r"(?:(?:\$|USD|£|GBP|CAD|C\$|PKR|Rs\.?)\s*\d[\d,]*(?:\s*[-–to]+\s*(?:\$|£|C\$)?\d[\d,]*)?)"
    r"|(?:\d{2,5}\s*(?:usd|dollars|gbp|pounds|cad|pkr|\/hr|per\s+hour))",
    re.IGNORECASE,
)

IGNORED_EMAIL_FRAGMENTS = (
    "example.com",
    "example.org",
    "sentry.io",
    "wixpress.com",
    "cloudflare.com",
    "schema.org",
    "w3.org",
    "noreply",
    "no-reply",
    "donotreply",
    "mailer-daemon",
    "privacy@",
    "abuse@",
    "legal@",
    "dmca@",
    "copyright@",
    "wght@",
    "email@domain",
    "your@email",
    "name@domain",
    "test@test",
    "user@example",
)
IGNORED_EMAIL_EXTS = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
    ".css", ".js", ".woff", ".woff2", ".ico", ".bmp",
)
SKIP_SCRAPE_DOMAINS = (
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "pinterest.com",
)
CONTACT_PATH_HINTS = ("contact", "about", "hire", "services", "team", "support", "quote")

COUNTRY_PATTERNS = {
    "USA": re.compile(r"\b(usa|u\.s\.a\.?|united states|america|california|texas|florida|new york|chicago|austin|seattle)\b|\.us\b", re.I),
    "UK": re.compile(r"\b(uk|u\.k\.?|united kingdom|britain|england|scotland|wales|london|manchester|birmingham)\b|\.co\.uk\b|\.uk\b", re.I),
    "Canada": re.compile(r"\b(canada|canadian|toronto|vancouver|montreal|calgary|ottawa|ontario|alberta)\b|\.ca\b", re.I),
    "Pakistan": re.compile(r"\b(pakistan|pakistani|karachi|lahore|islamabad|rawalpindi|faisalabad|peshawar|multan)\b|\.pk\b", re.I),
}

PAYMENT_PATTERNS = {
    "payoneer": re.compile(r"\bpayoneer\b", re.I),
    "invoice_or_bank": re.compile(r"\b(invoice|invoicing|bank transfer|wire transfer|wise|transferwise|swift|iban)\b", re.I),
    "other_online": re.compile(r"\b(paypal|stripe|upwork|fiverr|freelancer|escrow|crypto|usdt)\b", re.I),
    "remote_hire": re.compile(r"\b(freelance|freelancer|contractor|remote|consultant|one[- ]time project|fixed price)\b", re.I),
}

PROXMOX_KEYWORDS = (
    "proxmox", "pve", "pbs", "proxmox backup", "cluster", "ceph", "zfs",
    "virtualization", "hypervisor", "vmware", "esxi", "migrate", "migration",
    "homelab", "self-hosted", "self hosted", "lxc", "kvm", "dedicated server",
    "bare metal", "hetzner", "ovh", "firewall", "opnsense", "pfsense", "vlan",
)

INTENT_KEYWORDS = (
    "looking for", "need help", "hire", "hiring", "freelancer", "consultant",
    "admin", "sysadmin", "setup", "set up", "configure", "install", "migration",
    "migrate", "budget", "willing to pay", "quote", "dm me", "email me", "rfp",
    "help setting up", "need someone", "contractor", "expert needed",
)


def log(msg: str) -> None:
    print(f"[proxmox-lead-finder] {msg}", file=sys.stderr, flush=True)


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return ""
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/") + (
        f"?{parsed.query}" if parsed.query else ""
    )


def decode_cfemail(hex_str: str) -> str:
    try:
        key = int(hex_str[:2], 16)
        return "".join(
            chr(int(hex_str[i:i + 2], 16) ^ key)
            for i in range(2, len(hex_str), 2)
        )
    except Exception:
        return ""


def clean_email(raw: str) -> str | None:
    email = raw.strip().strip(".,;:()[]<>\"'").lower()
    if "@" not in email or email.startswith(".") or len(email) > 120:
        return None
    if any(email.endswith(ext) for ext in IGNORED_EMAIL_EXTS):
        return None
    if any(bad in email for bad in IGNORED_EMAIL_FRAGMENTS):
        return None
    local, _, domain = email.partition("@")
    if not local or "." not in domain or len(domain.split(".")[-1]) < 2:
        return None
    return email


def extract_emails_from_soup_and_text(soup: BeautifulSoup, text: str) -> list[str]:
    found: set[str] = set()

    for a in soup.select("a[href^='mailto:']"):
        href = a.get("href", "")
        candidate = href.split("mailto:", 1)[1].split("?", 1)[0]
        cleaned = clean_email(candidate)
        if cleaned:
            found.add(cleaned)

    for el in soup.select("[data-cfemail]"):
        decoded = decode_cfemail(el.get("data-cfemail", ""))
        cleaned = clean_email(decoded)
        if cleaned:
            found.add(cleaned)

    for m in EMAIL_RE.findall(text):
        cleaned = clean_email(m)
        if cleaned:
            found.add(cleaned)

    for local, domain, tld in OBFUSCATED_EMAIL_RE.findall(text):
        cleaned = clean_email(f"{local}@{domain}.{tld}")
        if cleaned:
            found.add(cleaned)

    return sorted(found)


def detect_countries(text: str, url: str = "") -> list[str]:
    haystack = f"{text} {url}"
    hits = [c for c, rx in COUNTRY_PATTERNS.items() if rx.search(haystack)]
    return hits


def detect_payment_signal(text: str) -> dict[str, Any]:
    explicit = bool(PAYMENT_PATTERNS["payoneer"].search(text))
    invoice_bank = bool(PAYMENT_PATTERNS["invoice_or_bank"].search(text))
    other = bool(PAYMENT_PATTERNS["other_online"].search(text))
    remote = bool(PAYMENT_PATTERNS["remote_hire"].search(text))

    if explicit:
        status = "explicit_payoneer"
    elif invoice_bank or remote:
        status = "likely_invoice_friendly"
    elif other:
        status = "other_payment_mentioned"
    else:
        status = "unknown_confirm_payoneer"

    return {
        "payoneer_status": status,
        "explicit_payoneer": explicit,
        "mentions_invoice_or_bank": invoice_bank,
        "mentions_remote_or_freelance": remote,
    }


def extract_numeric_budget_usd_hint(mentions: list[str]) -> float | None:
    """Roughly detects whether any mentioned budget is >= 100 USD equivalent."""
    values: list[float] = []
    for m in mentions:
        low = m.lower()
        nums = re.findall(r"\d[\d,]*", m)
        if not nums:
            continue
        try:
            # take max number in a range like $100-$300
            raw_val = float(nums[-1].replace(",", ""))
        except ValueError:
            continue
        if "pkr" in low or "rs" in low:
            # rough conversion (~280 PKR/USD) purely for sorting signal
            values.append(round(raw_val / 280.0, 2))
        elif "£" in low or "gbp" in low:
            values.append(round(raw_val * 1.25, 2))
        elif "cad" in low or "c$" in low:
            values.append(round(raw_val * 0.72, 2))
        else:
            values.append(raw_val)
    return max(values) if values else None


def score_lead(
    text: str,
    url: str,
    emails: list[str],
    budget_mentions: list[str],
    countries: list[str],
    payment_info: dict[str, Any],
) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    low = text.lower()

    p_hits = sum(1 for kw in PROXMOX_KEYWORDS if kw in low)
    if p_hits >= 2:
        score += 25
        reasons.append(f"strong proxmox context ({p_hits} keywords)")
    elif p_hits == 1:
        score += 12
        reasons.append("mentions proxmox/virtualization")

    i_hits = sum(1 for kw in INTENT_KEYWORDS if kw in low)
    if i_hits >= 2:
        score += 20
        reasons.append(f"buying/hiring intent ({i_hits} signals)")
    elif i_hits == 1:
        score += 10
        reasons.append("possible setup need")

    if emails:
        score += 20
        reasons.append(f"found {len(emails)} email(s)")

    est_budget = extract_numeric_budget_usd_hint(budget_mentions)
    if est_budget is not None:
        if est_budget >= 100:
            score += 20
            reasons.append(f"budget ~${est_budget:.0f}+")
        else:
            score += 5
            reasons.append(f"small budget mentioned (~${est_budget:.0f})")
    elif "budget" in low or "quote" in low or "paid" in low:
        score += 8
        reasons.append("mentions paid project/budget")

    if countries:
        score += 10
        reasons.append(f"target country: {', '.join(countries)}")

    if payment_info["explicit_payoneer"]:
        score += 15
        reasons.append("explicitly mentions Payoneer")
    elif payment_info["mentions_invoice_or_bank"] or payment_info["mentions_remote_or_freelance"]:
        score += 5
        reasons.append("remote/invoice friendly")

    # Slight penalty for obvious tutorial/vendor/docs sites
    parsed_host = urlparse(url).netloc.lower()
    if any(doc in parsed_host for doc in ("pve.proxmox.com", "wikipedia.org", "youtube.com", "github.com/proxmox")):
        score -= 20
        reasons.append("likely docs/reference site")

    return max(0, min(100, score)), reasons


def _search_ddgs_engine(engine: str, query: str, region: str, max_results: int, timelimit: str | None) -> list[dict[str, str]]:
    kwargs: dict[str, Any] = {
        "region": region,
        "safesearch": "off",
        "max_results": max_results,
        "backend": engine,
    }
    if timelimit:
        kwargs["timelimit"] = timelimit

    try:
        raw = DDGS(timeout=12).text(query, **kwargs)
    except Exception:
        # Retry once with global region if country code isn't supported by this engine
        kwargs["region"] = "wt-wt"
        raw = DDGS(timeout=12).text(query, **kwargs)

    results = []
    for item in raw or []:
        url = normalize_url(item.get("href", ""))
        if not url:
            continue
        results.append({
            "title": (item.get("title") or "").strip(),
            "url": url,
            "snippet": (item.get("body") or "").strip(),
            "engine": engine,
        })
    return results


def _search_ecosia(query: str, max_results: int) -> list[dict[str, str]]:
    with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=12.0) as client:
        resp = client.get("https://www.ecosia.org/search", params={"q": query})
        resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    results: list[dict[str, str]] = []
    seen: set[str] = set()

    for block in soup.select("div.result, article.result, section.mainline div[data-test-id='mainline-result-web']"):
        a = block.select_one("a.result__link, a[data-test-id='result-link'], h2 a")
        if not a:
            continue
        url = normalize_url(a.get("href", ""))
        if not url or "ecosia.org" in urlparse(url).netloc or url in seen:
            continue
        seen.add(url)
        title_el = block.select_one("h2, .result__title")
        snip_el = block.select_one(".result__description, p")
        results.append({
            "title": (title_el.get_text(" ", strip=True) if title_el else a.get_text(" ", strip=True)),
            "url": url,
            "snippet": (snip_el.get_text(" ", strip=True) if snip_el else ""),
            "engine": "ecosia",
        })
        if len(results) >= max_results:
            break
    return results


def _search_searxng(query: str, max_results: int) -> list[dict[str, str]]:
    custom = os.environ.get("SEARXNG_URL", "").strip().rstrip("/")
    instances = ([custom] if custom else []) + PUBLIC_SEARXNG_INSTANCES
    last_err: Exception | None = None

    for base in instances:
        try:
            with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=10.0) as client:
                resp = client.get(
                    f"{base}/search",
                    params={"q": query, "format": "json", "language": "en"},
                )
                resp.raise_for_status()
                data = resp.json()
            results: list[dict[str, str]] = []
            for item in (data.get("results") or [])[:max_results]:
                url = normalize_url(item.get("url", ""))
                if not url:
                    continue
                results.append({
                    "title": (item.get("title") or "").strip(),
                    "url": url,
                    "snippet": (item.get("content") or "").strip(),
                    "engine": "searxng",
                })
            if results:
                return results
        except Exception as e:
            last_err = e
            continue

    raise RuntimeError(f"All SearXNG instances unavailable: {last_err}")


def _run_single_engine(engine: str, query: str, region: str, max_results: int, timelimit: str | None) -> tuple[str, list[dict[str, str]], str | None]:
    try:
        if engine in DDGS_ENGINES:
            res = _search_ddgs_engine(engine, query, region, max_results, timelimit)
        elif engine == "ecosia":
            res = _search_ecosia(query, max_results)
        elif engine == "searxng":
            res = _search_searxng(query, max_results)
        else:
            return engine, [], f"Unknown engine: {engine}"
        return engine, res, None
    except Exception as e:
        log(f"Engine '{engine}' error: {e}")
        return engine, [], str(e)[:160]


def _fetch_page(client: httpx.Client, url: str) -> tuple[str, BeautifulSoup] | None:
    try:
        resp = client.get(url)
        ctype = resp.headers.get("content-type", "").lower()
        if resp.status_code >= 400 or ("html" not in ctype and "text" not in ctype):
            return None
        html = resp.text[:400_000]
        return html, BeautifulSoup(html, "html.parser")
    except Exception:
        return None


def _scrape_single_url(url: str, hint_title: str = "", hint_snippet: str = "") -> dict[str, Any]:
    url = normalize_url(url)
    host = urlparse(url).netloc.lower()
    base_result: dict[str, Any] = {
        "url": url,
        "domain": host,
        "title": hint_title,
        "snippet": hint_snippet[:400],
        "emails": [],
        "phones": [],
        "contact_links": [],
        "social_links": [],
        "budget_mentions": [],
        "estimated_budget_usd": None,
        "countries": detect_countries(f"{hint_title} {hint_snippet}", url),
        "payoneer_status": "unknown_confirm_payoneer",
        "explicit_payoneer": False,
        "lead_score": 0,
        "score_reasons": [],
        "scrape_status": "skipped",
    }

    if not url or any(skip in host for skip in SKIP_SCRAPE_DOMAINS):
        base_result["scrape_status"] = "skipped_blocked_domain"
        return base_result

    collected_emails: set[str] = set()
    collected_phones: set[str] = set()
    contact_links: list[str] = []
    social_links: set[str] = set()
    full_text_parts = [hint_title, hint_snippet]
    pages_checked: list[str] = []

    with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=12.0) as client:
        fetched = _fetch_page(client, url)
        if not fetched:
            base_result["scrape_status"] = "fetch_failed_used_snippet"
            payment_info = detect_payment_signal(" ".join(full_text_parts))
            budget_mentions = list(dict.fromkeys(BUDGET_RE.findall(" ".join(full_text_parts))))[:8]
            emails = sorted(set(clean_email(e) for e in EMAIL_RE.findall(" ".join(full_text_parts)) if clean_email(e)))
            countries = detect_countries(" ".join(full_text_parts), url)
            score, reasons = score_lead(" ".join(full_text_parts), url, emails, budget_mentions, countries, payment_info)
            base_result.update({
                "emails": emails,
                "budget_mentions": budget_mentions,
                "estimated_budget_usd": extract_numeric_budget_usd_hint(budget_mentions),
                "countries": countries,
                "payoneer_status": payment_info["payoneer_status"],
                "explicit_payoneer": payment_info["explicit_payoneer"],
                "lead_score": score,
                "score_reasons": reasons,
            })
            return base_result

        _, soup = fetched
        pages_checked.append(url)

        if soup.title and soup.title.string:
            base_result["title"] = soup.title.get_text(" ", strip=True)[:180]

        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            full_text_parts.append(meta_desc["content"])

        # Collect same-domain contact/about links & social profiles before stripping nav
        same_domain_candidates: list[str] = []
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            abs_url = urljoin(url, href)
            parsed_abs = urlparse(abs_url)
            if parsed_abs.scheme not in ("http", "https"):
                continue
            low_abs = abs_url.lower()
            link_text = a.get_text(" ", strip=True).lower()

            if any(soc in parsed_abs.netloc.lower() for soc in ("linkedin.com/", "x.com/", "twitter.com/", "github.com/", "upwork.com/", "reddit.com/u/")):
                if len(social_links) < 6:
                    social_links.add(abs_url)

            if parsed_abs.netloc.lower() == host and abs_url.rstrip("/") != url.rstrip("/"):
                if any(h in parsed_abs.path.lower() or h in link_text for h in CONTACT_PATH_HINTS):
                    if abs_url not in same_domain_candidates:
                        same_domain_candidates.append(abs_url)

        raw_emails = extract_emails_from_soup_and_text(soup, soup.get_text(" ", strip=True))
        collected_emails.update(raw_emails)

        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        visible_text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:12_000]
        full_text_parts.append(visible_text)

        for ph in PHONE_RE.findall(visible_text)[:3]:
            if len(re.sub(r"\D", "", ph)) >= 10:
                collected_phones.add(ph.strip())

        # Follow up to 2 contact/about pages if no email found yet
        if not collected_emails and same_domain_candidates:
            for c_url in same_domain_candidates[:2]:
                time.sleep(0.4)
                c_fetched = _fetch_page(client, c_url)
                if not c_fetched:
                    continue
                _, c_soup = c_fetched
                pages_checked.append(c_url)
                contact_links.append(c_url)
                c_emails = extract_emails_from_soup_and_text(c_soup, c_soup.get_text(" ", strip=True))
                collected_emails.update(c_emails)
                for tag in c_soup(["script", "style", "noscript", "svg"]):
                    tag.decompose()
                c_text = re.sub(r"\s+", " ", c_soup.get_text(" ", strip=True))[:6_000]
                full_text_parts.append(c_text)
                for ph in PHONE_RE.findall(c_text)[:2]:
                    if len(re.sub(r"\D", "", ph)) >= 10:
                        collected_phones.add(ph.strip())
                if collected_emails:
                    break
        else:
            contact_links = same_domain_candidates[:3]

    combined_text = " ".join(full_text_parts)
    budget_mentions = list(dict.fromkeys(BUDGET_RE.findall(combined_text)))[:10]
    countries = detect_countries(combined_text, url)
    payment_info = detect_payment_signal(combined_text)
    emails_list = sorted(collected_emails)
    score, reasons = score_lead(combined_text, url, emails_list, budget_mentions, countries, payment_info)

    base_result.update({
        "snippet": (hint_snippet or visible_text)[:420],
        "emails": emails_list,
        "phones": sorted(collected_phones)[:4],
        "contact_links": contact_links[:4],
        "social_links": sorted(social_links)[:6],
        "budget_mentions": budget_mentions,
        "estimated_budget_usd": extract_numeric_budget_usd_hint(budget_mentions),
        "countries": countries,
        "payoneer_status": payment_info["payoneer_status"],
        "explicit_payoneer": payment_info["explicit_payoneer"],
        "lead_score": score,
        "score_reasons": reasons,
        "pages_checked": pages_checked,
        "scrape_status": "ok",
    })
    return base_result


# ===================== MCP TOOLS =====================

@mcp.tool()
def list_search_engines() -> dict[str, Any]:
    """List the 10 free search engines supported by this scraper (no API keys required)."""
    return {
        "total_engines": len(ALL_ENGINES),
        "engines": ALL_ENGINES,
        "note": (
            "DDGS engines run via the ddgs metasearch library. "
            "ecosia and searxng run directly via HTTP. "
            "Set env var SEARXNG_URL to use your own self-hosted SearXNG instance."
        ),
    }


@mcp.tool()
def build_proxmox_queries(
    countries: list[str] | None = None,
    min_budget_usd: int = 100,
    payoneer_mode: str = "smart",
) -> dict[str, Any]:
    """Generate targeted lead-finding search queries for Proxmox setup clients.

    Args:
        countries: Subset of ['USA', 'UK', 'Canada', 'Pakistan']. Defaults to all 4.
        min_budget_usd: Target minimum budget in USD (default 100).
        payoneer_mode: 'smart' (remote/invoice-friendly leads + Payoneer check) or 'strict' (explicitly mentions Payoneer).
    """
    target_countries = countries or ["USA", "UK", "Canada", "Pakistan"]
    queries: list[dict[str, str]] = []

    if payoneer_mode == "strict":
        base_templates = [
            'proxmox setup "payoneer"',
            '"proxmox" (hire OR "looking for" OR "need help") "payoneer"',
            '"proxmox" freelancer OR consultant "payoneer"',
            '("vmware to proxmox" OR "proxmox cluster" OR "proxmox backup") "payoneer"',
        ]
    else:
        base_templates = [
            '"proxmox" ("looking for" OR "need help" OR "hiring") (setup OR install OR migrate) email OR "@"',
            '"proxmox" ("budget" OR "${budget}" OR "$200" OR "$300" OR "$500") (setup OR server OR cluster)',
            '("vmware to proxmox" OR "esxi to proxmox") (consultant OR help OR hire OR quote) {country}',
            '"proxmox" ("freelancer" OR "contractor" OR "consultant") (setup OR configure) {country}',
            '"proxmox" ("small business" OR agency OR MSP) ("need" OR "looking for") contact {country}',
            'site:reddit.com ("forhire" OR "slavelabour" OR "homelab" OR "proxmox" OR "sysadmin") "proxmox" ("$" OR "budget" OR "pay" OR "hire")',
            '"proxmox" "payoneer" OR "invoice" OR "wise" (setup OR admin OR server)',
        ]

    for country in target_countries:
        region = COUNTRY_REGIONS.get(country, "wt-wt")
        for tpl in base_templates:
            q = tpl.format(country=f'"{country}"', budget=min_budget_usd)
            queries.append({"country": country, "region": region, "query": q})

    # Deduplicate identical queries
    seen: set[str] = set()
    unique_queries = []
    for item in queries:
        if item["query"] not in seen:
            seen.add(item["query"])
            unique_queries.append(item)

    return {
        "payoneer_mode": payoneer_mode,
        "min_budget_usd": min_budget_usd,
        "countries": target_countries,
        "total_queries": len(unique_queries),
        "queries": unique_queries,
    }


@mcp.tool()
def search_10_engines(
    query: str,
    country: str = "USA",
    max_results_per_engine: int = 8,
    timelimit: str | None = "y",
    engines: list[str] | None = None,
) -> dict[str, Any]:
    """Search a query across all 10 free search engines in parallel and deduplicate URLs.

    Args:
        query: Search query string.
        country: One of 'USA', 'UK', 'Canada', 'Pakistan' (sets locale hint).
        max_results_per_engine: Max results requested per search engine (1-20).
        timelimit: Optional freshness filter: 'd' (day), 'w' (week), 'm' (month), 'y' (year), or None.
        engines: Optional subset of engines. Defaults to all 10 free engines.
    """
    selected = [e.lower() for e in (engines or ALL_ENGINES) if e.lower() in ALL_ENGINES]
    if not selected:
        selected = ALL_ENGINES

    region = COUNTRY_REGIONS.get(country, "wt-wt")
    max_results_per_engine = max(1, min(20, max_results_per_engine))

    dedup: dict[str, dict[str, Any]] = {}
    engine_status: dict[str, dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {
            pool.submit(_run_single_engine, eng, query, region, max_results_per_engine, timelimit): eng
            for eng in selected
        }
        for fut in as_completed(futures):
            eng, res, err = fut.result()
            engine_status[eng] = {
                "count": len(res),
                "ok": err is None and len(res) > 0,
                "error": err,
            }
            for item in res:
                u = item["url"]
                if u in dedup:
                    if eng not in dedup[u]["engines"]:
                        dedup[u]["engines"].append(eng)
                    if len(item["snippet"]) > len(dedup[u]["snippet"]):
                        dedup[u]["snippet"] = item["snippet"]
                else:
                    dedup[u] = {
                        "title": item["title"],
                        "url": u,
                        "snippet": item["snippet"],
                        "engines": [eng],
                    }

    ranked = sorted(dedup.values(), key=lambda x: len(x["engines"]), reverse=True)
    return {
        "query": query,
        "country": country,
        "engines_queried": len(selected),
        "engines_succeeded": sum(1 for s in engine_status.values() if s["ok"]),
        "engine_status": engine_status,
        "total_unique_results": len(ranked),
        "results": ranked,
    }


@mcp.tool()
def scrape_leads(
    items: list[dict[str, str]],
    require_email: bool = False,
    min_score: int = 0,
) -> dict[str, Any]:
    """Visit URLs, follow contact/about pages if needed, extract emails/details, and score leads.

    Args:
        items: List of dicts with at least 'url' (optional: 'title', 'snippet'). Max 25 per call.
        require_email: If True, only return leads where at least one email address was found.
        min_score: Minimum lead score (0-100) to include in output.
    """
    batch = items[:25]
    scraped: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [
            pool.submit(
                _scrape_single_url,
                it.get("url", ""),
                it.get("title", ""),
                it.get("snippet", ""),
            )
            for it in batch
            if it.get("url")
        ]
        for fut in as_completed(futures):
            try:
                scraped.append(fut.result())
            except Exception as e:
                log(f"Scrape worker error: {e}")

    filtered = [
        lead for lead in scraped
        if (not require_email or len(lead["emails"]) > 0)
        and lead["lead_score"] >= min_score
    ]
    filtered.sort(key=lambda x: (x["lead_score"], len(x["emails"])), reverse=True)

    return {
        "scraped_count": len(scraped),
        "returned_count": len(filtered),
        "with_emails_count": sum(1 for x in filtered if x["emails"]),
        "leads": filtered,
    }


@mcp.tool()
def save_leads_csv(
    leads: list[dict[str, Any]],
    output_path: str = "",
) -> dict[str, Any]:
    """Save or append deduplicated leads into a CSV file (defaults to Desktop/proxmox_leads.csv).

    Args:
        leads: List of lead dicts (typically returned by scrape_leads).
        output_path: Optional full file path. Defaults to ~/Desktop/proxmox_leads.csv.
    """
    target = Path(output_path).expanduser() if output_path else (Path.home() / "Desktop" / "proxmox_leads.csv")
    target.parent.mkdir(parents=True, exist_ok=True)

    columns = [
        "lead_score",
        "title",
        "url",
        "domain",
        "emails",
        "phones",
        "countries",
        "estimated_budget_usd",
        "budget_mentions",
        "payoneer_status",
        "explicit_payoneer",
        "contact_links",
        "social_links",
        "snippet",
        "score_reasons",
        "notes",
    ]

    existing_urls: set[str] = set()
    file_exists = target.exists() and target.stat().st_size > 0
    if file_exists:
        with target.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("url"):
                    existing_urls.add(row["url"].strip())

    added = 0
    skipped = 0
    with target.open("a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        if not file_exists:
            writer.writeheader()
        for lead in leads:
            u = (lead.get("url") or "").strip()
            if not u or u in existing_urls:
                skipped += 1
                continue
            existing_urls.add(u)
            writer.writerow({
                "lead_score": lead.get("lead_score", ""),
                "title": (lead.get("title") or "")[:200],
                "url": u,
                "domain": lead.get("domain", ""),
                "emails": "; ".join(lead.get("emails") or []) if isinstance(lead.get("emails"), list) else lead.get("emails", ""),
                "phones": "; ".join(lead.get("phones") or []) if isinstance(lead.get("phones"), list) else lead.get("phones", ""),
                "countries": ", ".join(lead.get("countries") or []) if isinstance(lead.get("countries"), list) else lead.get("countries", ""),
                "estimated_budget_usd": lead.get("estimated_budget_usd", ""),
                "budget_mentions": "; ".join(lead.get("budget_mentions") or []) if isinstance(lead.get("budget_mentions"), list) else lead.get("budget_mentions", ""),
                "payoneer_status": lead.get("payoneer_status", ""),
                "explicit_payoneer": lead.get("explicit_payoneer", False),
                "contact_links": "; ".join(lead.get("contact_links") or []) if isinstance(lead.get("contact_links"), list) else lead.get("contact_links", ""),
                "social_links": "; ".join(lead.get("social_links") or []) if isinstance(lead.get("social_links"), list) else lead.get("social_links", ""),
                "snippet": (lead.get("snippet") or "").replace("\n", " ")[:400],
                "score_reasons": "; ".join(lead.get("score_reasons") or []) if isinstance(lead.get("score_reasons"), list) else lead.get("score_reasons", ""),
                "notes": lead.get("notes", ""),
            })
            added += 1

    return {
        "file_path": str(target),
        "added_rows": added,
        "skipped_duplicates": skipped,
    }


@mcp.prompt()
def find_proxmox_clients(
    countries: str = "USA, UK, Canada, Pakistan",
    min_budget_usd: int = 100,
    payoneer_mode: str = "smart",
) -> str:
    """One-click prompt to run the full Proxmox client-finding agent workflow."""
    return (
        f"Run the Proxmox Lead Finder workflow to find real prospective clients for Proxmox server setup.\n"
        f"- Target countries: {countries}\n"
        f"- Target budget: ${min_budget_usd}–$300+ USD\n"
        f"- Payoneer mode: {payoneer_mode}\n"
        f"Steps:\n"
        f"1. Call build_proxmox_queries for the target countries.\n"
        f"2. Run search_10_engines on the best 4–6 diverse queries (include explicit Proxmox setup requests, "
        f"migrations from VMware/ESXi, and freelance/Payoneer-friendly buyers).\n"
        f"3. Filter out vendor docs, tutorials, Wikipedia, news articles, and competing freelancers offering services.\n"
        f"4. Call scrape_leads on the top 20–25 most promising URLs to extract emails, phones, contact pages, "
        f"country signals, budget mentions, and Payoneer signals.\n"
        f"5. Save qualified leads using save_leads_csv (to Desktop/proxmox_leads.csv).\n"
        f"6. Present a ranked markdown table with: Score, Lead/Company, Country, Budget Signal, Payoneer Status, "
        f"Emails, Contact/URL, and Why They Fit. Then draft 1 short personalized outreach email (confirming "
        f"Payoneer payment availability) for the top 3 leads."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")