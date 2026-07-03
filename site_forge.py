"""Site Forge — CLI tool to generate multilingual static websites for local businesses."""

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

import anthropic
import httpx
from bs4 import BeautifulSoup
from colorthief import ColorThief
from dotenv import dotenv_values, set_key
from jinja2 import Environment, FileSystemLoader
from PIL import Image
from rich.console import Console
from rich.panel import Panel
from rich.progress import track
from rich.prompt import Confirm, Prompt
from rich.table import Table

console = Console()
SCRIPT_DIR = Path(__file__).resolve().parent
ENV_PATH = SCRIPT_DIR / ".env"
DEFAULT_ROOT = r"C:\Users\denin\Documents\01 - Destino Final - Folders\01 - AI Projects\09 - website-developer"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_env():
    return dotenv_values(ENV_PATH)


def save_env_key(key: str, value: str):
    set_key(str(ENV_PATH), key, value)


def get_projects_root() -> Path:
    env = load_env()
    root = env.get("PROJECTS_ROOT", "").strip()
    if root:
        return Path(root)
    console.print(f"\n[yellow]PROJECTS_ROOT not set in .env[/yellow]")
    root = Prompt.ask("Projects root directory", default=DEFAULT_ROOT)
    save_env_key("PROJECTS_ROOT", root)
    return Path(root)


def rgb_to_hex(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"


def luminance(r, g, b):
    return 0.299 * r + 0.587 * g + 0.114 * b


def saturation(r, g, b):
    mx = max(r, g, b)
    mn = min(r, g, b)
    if mx == 0:
        return 0
    return (mx - mn) / mx


# ---------------------------------------------------------------------------
# Module 1: Interactive inputs
# ---------------------------------------------------------------------------

def gather_inputs(config: dict | None = None) -> dict:
    console.print(Panel("[bold cyan]Site Forge[/bold cyan] — Local Business Website Generator", expand=False))

    if config:
        domain = config["domain"]
        subdomain = config["subdomain"]
        root = get_projects_root()
        project_dir = root / subdomain
        project_dir.mkdir(parents=True, exist_ok=True)
        languages = [l.strip().lower() for l in config.get("languages", "fr,en").split(",")]

        mimic_dir = project_dir / "assets" / "images" / "mimic"
        mimic_dir.mkdir(parents=True, exist_ok=True)
        screenshot_path = None
        existing = list(mimic_dir.glob("*.png")) + list(mimic_dir.glob("*.jpg")) + list(mimic_dir.glob("*.jpeg"))
        if existing:
            screenshot_path = existing[0]
        elif config.get("screenshot_path"):
            src = Path(config["screenshot_path"])
            if src.exists():
                import shutil
                dest = mimic_dir / src.name
                shutil.copy2(src, dest)
                screenshot_path = dest

        use_google = config.get("use_google", False)
        google_key = ""
        if use_google:
            env = load_env()
            google_key = env.get("GOOGLE_PLACES_API_KEY", "").strip()
            if not google_key:
                google_key = config.get("google_key", "")
                if google_key:
                    save_env_key("GOOGLE_PLACES_API_KEY", google_key)

        mood_description = config.get("mood_description", "")

        console.print(f"  Domain:   {domain}")
        console.print(f"  Subdom:   {subdomain}")
        console.print(f"  Langs:    {', '.join(languages)}")
        console.print(f"  Google:   {'yes' if use_google else 'no'}")
        console.print(f"  Business: {config.get('business_query', '')}")
        if mood_description:
            console.print(f"  Mood:     {mood_description}")

        return {
            "domain": domain,
            "subdomain": subdomain,
            "project_dir": project_dir,
            "business_query": config.get("business_query", ""),
            "languages": languages,
            "screenshot_path": screenshot_path,
            "mood_description": mood_description,
            "use_google": use_google,
            "google_key": google_key,
        }

    domain = Prompt.ask("\n[bold]Full domain[/bold] (e.g. zynox.ca)")
    subdomain = Prompt.ask("[bold]Subdomain[/bold] (becomes project folder name)")

    root = get_projects_root()
    project_dir = root / subdomain

    if project_dir.exists():
        if not Confirm.ask(f"[yellow]{project_dir} already exists. Overwrite?[/yellow]", default=False):
            console.print("[red]Aborted.[/red]")
            sys.exit(0)

    business_query = Prompt.ask("\n[bold]Business name + location[/bold] (e.g. 'Cafe Olimpico, Montreal')")

    langs_input = Prompt.ask("[bold]Languages[/bold] (comma-separated ISO codes, first=default)", default="fr,en")
    languages = [l.strip().lower() for l in langs_input.split(",") if l.strip()]

    # Reference screenshot
    mimic_dir = project_dir / "assets" / "images" / "mimic"
    mimic_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = None
    existing = list(mimic_dir.glob("*.png")) + list(mimic_dir.glob("*.jpg")) + list(mimic_dir.glob("*.jpeg"))
    if existing:
        console.print(f"\n[green]Found reference screenshot:[/green] {existing[0].name}")
        if Confirm.ask("Use this screenshot?", default=True):
            screenshot_path = existing[0]
    mood_description = ""
    if not screenshot_path:
        console.print("\n[bold]Color identity[/bold] — choose one:")
        console.print("  1. Upload a screenshot of a website to mimic its colors")
        console.print("  2. Describe the mood/feeling you want (e.g. 'love, calm, tenderness, warm tones')")
        console.print("  3. Skip (use default palette)")
        color_choice = Prompt.ask("Choice", choices=["1", "2", "3"], default="3")
        if color_choice == "1":
            path_input = Prompt.ask("Path to reference screenshot (PNG/JPG)")
            if path_input:
                src = Path(path_input)
                if src.exists():
                    import shutil
                    dest = mimic_dir / src.name
                    shutil.copy2(src, dest)
                    screenshot_path = dest
                    console.print(f"[green]Copied to {dest}[/green]")
                else:
                    console.print(f"[red]File not found: {src}[/red]")
        elif color_choice == "2":
            mood_description = Prompt.ask("Describe the mood, feeling, or style you want")

    # Google Places opt-in
    use_google = Confirm.ask("\n[bold]Use Google Places API?[/bold]", default=True)
    google_key = ""
    if use_google:
        env = load_env()
        existing_key = env.get("GOOGLE_PLACES_API_KEY", "").strip()
        if existing_key:
            console.print(f"[green]Google Places key found in .env[/green]")
            google_key = existing_key
        else:
            google_key = Prompt.ask("Google Places API key")
            if not google_key.strip():
                console.print("[red]No key provided. Get one at https://console.cloud.google.com[/red]")
                sys.exit(1)
            save_env_key("GOOGLE_PLACES_API_KEY", google_key.strip())

    return {
        "domain": domain,
        "subdomain": subdomain,
        "project_dir": project_dir,
        "business_query": business_query,
        "languages": languages,
        "screenshot_path": screenshot_path,
        "mood_description": mood_description,
        "use_google": use_google,
        "google_key": google_key,
    }


# ---------------------------------------------------------------------------
# Module 2: Google Places data collection
# ---------------------------------------------------------------------------

def fetch_google_places(query: str, api_key: str) -> dict:
    console.print("\n[cyan]Fetching from Google Places API...[/cyan]")
    base = "https://maps.googleapis.com/maps/api/place"

    # Text search to find place
    resp = httpx.get(f"{base}/textsearch/json", params={"query": query, "key": api_key}, timeout=15)
    resp.raise_for_status()
    results = resp.json().get("results", [])
    if not results:
        console.print("[red]No results found on Google Places.[/red]")
        return {}

    place = results[0]
    place_id = place["place_id"]

    # Place details
    detail_resp = httpx.get(
        f"{base}/details/json",
        params={
            "place_id": place_id,
            "fields": "name,formatted_address,formatted_phone_number,website,opening_hours,rating,user_ratings_total,geometry,types,photos,reviews",
            "key": api_key,
        },
        timeout=15,
    )
    detail_resp.raise_for_status()
    detail = detail_resp.json().get("result", {})

    photos_refs = []
    for p in detail.get("photos", [])[:10]:
        photos_refs.append(p.get("photo_reference", ""))

    geo = detail.get("geometry", {}).get("location", {})
    hours_data = detail.get("opening_hours", {})

    data = {
        "name": detail.get("name", ""),
        "address": detail.get("formatted_address", ""),
        "phone": detail.get("formatted_phone_number", ""),
        "website": detail.get("website", ""),
        "hours": hours_data.get("weekday_text", []),
        "rating": detail.get("rating"),
        "review_count": detail.get("user_ratings_total"),
        "lat": geo.get("lat"),
        "lng": geo.get("lng"),
        "categories": detail.get("types", []),
        "photo_refs": photos_refs,
        "reviews": [
            {
                "author": r.get("author_name", ""),
                "rating": r.get("rating", 5),
                "text": r.get("text", ""),
                "time": r.get("relative_time_description", ""),
            }
            for r in detail.get("reviews", [])
        ],
        "source": "google_places",
    }
    console.print(f"[green]Found: {data['name']}[/green]")
    return data


def manual_business_input() -> dict:
    console.print("\n[cyan]Manual business data entry (press Enter to skip any field):[/cyan]")
    fields = ["name", "address", "phone", "website", "email"]
    data = {}
    for f in fields:
        val = Prompt.ask(f"  {f.capitalize()}", default="")
        if val:
            data[f] = val

    hours_input = Prompt.ask("  Hours (e.g. 'Mon-Fri 9-5, Sat 10-3')", default="")
    data["hours"] = [h.strip() for h in hours_input.split(",")] if hours_input else []

    lat = Prompt.ask("  Latitude", default="")
    lng = Prompt.ask("  Longitude", default="")
    data["lat"] = float(lat) if lat else None
    data["lng"] = float(lng) if lng else None
    data["photo_refs"] = []
    data["source"] = "manual"
    return data


# ---------------------------------------------------------------------------
# Module 3: Website scraping
# ---------------------------------------------------------------------------

def scrape_business_website(url: str) -> dict:
    if not url:
        return {}
    console.print(f"\n[cyan]Scraping business website: {url}[/cyan]")

    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        robots_resp = httpx.get(robots_url, timeout=10, follow_redirects=True)
        if robots_resp.status_code == 200 and "Disallow: /" in robots_resp.text:
            first_line = robots_resp.text.split("\n")
            for line in first_line:
                if line.strip().startswith("Disallow: /") and line.strip() == "Disallow: /":
                    console.print("[yellow]robots.txt disallows scraping. Skipping.[/yellow]")
                    return {}
    except Exception:
        pass

    try:
        resp = httpx.get(url, timeout=15, follow_redirects=True)
        resp.raise_for_status()
    except Exception as e:
        console.print(f"[red]Failed to fetch website: {e}[/red]")
        return {}

    soup = BeautifulSoup(resp.text, "lxml")

    meta_desc = ""
    meta_tag = soup.find("meta", attrs={"name": "description"})
    if meta_tag:
        meta_desc = meta_tag.get("content", "")

    og_image = ""
    og_tag = soup.find("meta", attrs={"property": "og:image"})
    if og_tag:
        og_image = og_tag.get("content", "")
        if og_image and not og_image.startswith("http"):
            og_image = urljoin(url, og_image)

    og_title = ""
    og_t = soup.find("meta", attrs={"property": "og:title"})
    if og_t:
        og_title = og_t.get("content", "")

    logo_url = ""
    logo_link = soup.find("link", attrs={"rel": re.compile(r"icon", re.I)})
    if logo_link and logo_link.get("href"):
        logo_url = urljoin(url, logo_link["href"])
    if not logo_url:
        logo_img = soup.select_one("a.logo img, .logo img, header img, a.navbar-brand img, .site-logo img")
        if logo_img and logo_img.get("src"):
            logo_url = urljoin(url, logo_img["src"])
    if not logo_url:
        apple_icon = soup.find("link", attrs={"rel": "apple-touch-icon"})
        if apple_icon and apple_icon.get("href"):
            logo_url = urljoin(url, apple_icon["href"])

    emails = list(set(re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", resp.text)))

    social_patterns = {
        "instagram": r"https?://(?:www\.)?instagram\.com/[^\"'\s]+",
        "facebook": r"https?://(?:www\.)?facebook\.com/[^\"'\s]+",
        "tiktok": r"https?://(?:www\.)?tiktok\.com/@[^\"'\s]+",
        "youtube": r"https?://(?:www\.)?youtube\.com/[^\"'\s]+",
        "linkedin": r"https?://(?:www\.)?linkedin\.com/[^\"'\s]+",
        "twitter": r"https?://(?:www\.)?(?:twitter|x)\.com/[^\"'\s]+",
        "whatsapp": r"https?://(?:wa\.me|api\.whatsapp\.com)/[^\"'\s]+",
    }
    social = {}
    for platform, pattern in social_patterns.items():
        matches = re.findall(pattern, resp.text)
        if matches:
            social[platform] = matches[0]

    headings = []
    for tag in ["h1", "h2", "h3"]:
        for el in soup.find_all(tag):
            text = el.get_text(strip=True)
            if text:
                headings.append(text)

    result = {
        "meta_description": meta_desc,
        "og_image": og_image,
        "og_title": og_title,
        "logo_url": logo_url,
        "emails": emails,
        "social": social,
        "headings": headings[:20],
    }
    console.print(f"[green]Scraped website data ({len(headings)} headings, {len(emails)} emails)[/green]")
    return result


# ---------------------------------------------------------------------------
# Module 4: Image download
# ---------------------------------------------------------------------------

def download_images(business_data: dict, web_data: dict, project_dir: Path, google_key: str) -> list:
    img_dir = project_dir / "assets" / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    counter = 1

    photo_refs = business_data.get("photo_refs", [])
    if photo_refs and google_key:
        console.print(f"\n[cyan]Downloading {len(photo_refs)} Google Places photos...[/cyan]")
        for ref in track(photo_refs, description="Downloading photos"):
            url = (
                f"https://maps.googleapis.com/maps/api/place/photo"
                f"?maxwidth=1200&photo_reference={ref}&key={google_key}"
            )
            try:
                resp = httpx.get(url, timeout=20, follow_redirects=True)
                if resp.status_code == 200:
                    fname = f"photo-{counter:02d}.jpg"
                    fpath = img_dir / fname
                    fpath.write_bytes(resp.content)
                    manifest.append({"source": url, "local": fname, "alt": business_data.get("name", "")})
                    counter += 1
            except Exception:
                pass

    og_image = web_data.get("og_image", "")
    if og_image:
        try:
            resp = httpx.get(og_image, timeout=15, follow_redirects=True)
            if resp.status_code == 200:
                ext = Path(urlparse(og_image).path).suffix or ".jpg"
                fname = f"photo-{counter:02d}{ext}"
                fpath = img_dir / fname
                fpath.write_bytes(resp.content)
                manifest.append({"source": og_image, "local": fname, "alt": "og:image"})
                counter += 1
        except Exception:
            pass

    manifest_path = img_dir / "images.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"[green]Total gallery images: {len(manifest)}[/green]")
    return manifest


def generate_service_illustrations(palette: dict, img_dir: Path) -> list:
    primary = palette.get("primary", "#1e3a5f")
    raw_secondary = palette.get("secondary", "#6b7280")
    accent = palette.get("accent", "#d97706")
    bg = palette.get("background", "#f5f5f5")
    text_color = palette.get("text", "#1a1a1a")
    # Ensure secondary is dark enough for visibility; if too light use a neutral gray
    def _is_light(hex_color):
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return (r * 299 + g * 587 + b * 114) / 1000 > 180
    secondary = "#6b7280" if _is_light(raw_secondary) else raw_secondary
    light_bg = "#e8f0f5"

    illustrations = {
        "photo-service-01.svg": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">
  <defs><linearGradient id="bg1" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="{light_bg}"/><stop offset="100%" stop-color="{secondary}" stop-opacity="0.15"/></linearGradient></defs>
  <rect width="800" height="500" fill="url(#bg1)"/>
  <rect x="250" y="180" width="300" height="180" rx="20" fill="#fff" stroke="{primary}" stroke-width="3"/>
  <ellipse cx="400" cy="270" rx="100" ry="60" fill="{light_bg}" stroke="{primary}" stroke-width="2"/>
  <ellipse cx="400" cy="280" rx="15" ry="8" fill="{secondary}"/>
  <rect x="385" y="140" width="30" height="60" rx="5" fill="{secondary}"/>
  <path d="M370 140 Q400 110 430 140" stroke="{secondary}" stroke-width="12" fill="none" stroke-linecap="round"/>
  <ellipse cx="400" cy="310" rx="4" ry="6" fill="{primary}" opacity="0.7"/>
  <ellipse cx="395" cy="325" rx="3" ry="5" fill="{primary}" opacity="0.5"/>
  <g transform="translate(580, 200) rotate(30)"><rect x="-8" y="0" width="16" height="120" rx="4" fill="{accent}"/><path d="M-20 -10 L0 -30 L20 -10 L12 -10 L12 0 L-12 0 L-12 -10Z" fill="{accent}"/></g>
  <text x="400" y="440" text-anchor="middle" font-family="Arial, sans-serif" font-size="24" font-weight="700" fill="{primary}">Professional Plumbing Repairs</text>
  <text x="400" y="470" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" fill="{secondary}">Expert sink, faucet &amp; fixture services</text>
</svg>''',
        "photo-service-02.svg": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">
  <defs><linearGradient id="bg2" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="{bg}"/><stop offset="100%" stop-color="{secondary}" stop-opacity="0.12"/></linearGradient></defs>
  <rect width="800" height="500" fill="url(#bg2)"/>
  <rect x="310" y="80" width="180" height="300" rx="15" fill="#e5e7eb" stroke="{primary}" stroke-width="3"/>
  <rect x="330" y="100" width="140" height="40" rx="8" fill="{primary}"/>
  <circle cx="400" cy="120" r="12" fill="{accent}"/>
  <circle cx="400" cy="200" r="30" fill="#fff" stroke="{secondary}" stroke-width="2"/>
  <line x1="400" y1="200" x2="400" y2="178" stroke="{accent}" stroke-width="3" stroke-linecap="round"/>
  <rect x="350" y="380" width="20" height="60" fill="{secondary}"/>
  <rect x="430" y="380" width="20" height="60" fill="{secondary}"/>
  <path d="M360 70 Q365 55 370 70" stroke="{accent}" stroke-width="2.5" fill="none" opacity="0.6"/>
  <path d="M390 65 Q395 48 400 65" stroke="{accent}" stroke-width="2.5" fill="none" opacity="0.7"/>
  <path d="M420 70 Q425 55 430 70" stroke="{accent}" stroke-width="2.5" fill="none" opacity="0.6"/>
  <circle cx="560" cy="180" r="40" fill="{primary}"/>
  <path d="M540 180 L555 195 L580 165" stroke="#fff" stroke-width="5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="400" y="440" text-anchor="middle" font-family="Arial, sans-serif" font-size="24" font-weight="700" fill="{primary}">Water Heater Installation</text>
  <text x="400" y="470" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" fill="{secondary}">Reliable hot water, year-round</text>
</svg>''',
        "photo-service-03.svg": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">
  <defs><linearGradient id="bg3" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#f7f8fa"/><stop offset="100%" stop-color="{secondary}" stop-opacity="0.1"/></linearGradient></defs>
  <rect width="800" height="500" fill="url(#bg3)"/>
  <rect x="200" y="100" width="400" height="40" rx="20" fill="{secondary}"/>
  <rect x="380" y="130" width="40" height="200" fill="{secondary}"/>
  <rect x="380" y="140" width="40" height="180" fill="#4a5568"/>
  <rect x="390" y="145" width="20" height="170" fill="#e5e7eb"/>
  <ellipse cx="400" cy="250" rx="18" ry="12" fill="{accent}" opacity="0.8"/>
  <path d="M400 290 L400 340" stroke="{primary}" stroke-width="4" stroke-linecap="round"/>
  <path d="M390 330 L400 345 L410 330" fill="{primary}"/>
  <g transform="translate(580, 150)"><rect x="-30" y="-20" width="60" height="45" rx="8" fill="{primary}"/><circle cx="0" cy="5" r="14" fill="#4a5568" stroke="#e5e7eb" stroke-width="2"/><circle cx="0" cy="5" r="6" fill="{primary}"/></g>
  <text x="580" y="210" text-anchor="middle" font-family="Arial" font-size="13" fill="{primary}" font-weight="600">Camera</text>
  <text x="580" y="228" text-anchor="middle" font-family="Arial" font-size="13" fill="{primary}" font-weight="600">Inspection</text>
  <text x="400" y="440" text-anchor="middle" font-family="Arial, sans-serif" font-size="24" font-weight="700" fill="{primary}">Drain Cleaning &amp; Inspection</text>
  <text x="400" y="470" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" fill="{secondary}">Clear blockages, restore flow</text>
</svg>''',
        "photo-service-04.svg": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">
  <defs><linearGradient id="bg4" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="{bg}"/><stop offset="100%" stop-color="{secondary}" stop-opacity="0.1"/></linearGradient></defs>
  <rect width="800" height="500" fill="url(#bg4)"/>
  <path d="M180 280 L180 220 Q180 180 220 180 L580 180 Q620 180 620 220 L620 280" stroke="{primary}" stroke-width="4" fill="#fff"/>
  <rect x="175" y="275" width="450" height="12" rx="6" fill="{primary}"/>
  <path d="M210 287 Q205 310 215 310" stroke="{secondary}" stroke-width="4" fill="none" stroke-linecap="round"/>
  <path d="M590 287 Q595 310 585 310" stroke="{secondary}" stroke-width="4" fill="none" stroke-linecap="round"/>
  <rect x="560" y="80" width="8" height="100" fill="{secondary}"/>
  <rect x="540" y="75" width="50" height="15" rx="7" fill="{secondary}"/>
  <line x1="550" y1="103" x2="548" y2="140" stroke="{primary}" stroke-width="1.5" opacity="0.4"/>
  <line x1="558" y1="103" x2="556" y2="145" stroke="{primary}" stroke-width="1.5" opacity="0.5"/>
  <line x1="566" y1="103" x2="564" y2="142" stroke="{primary}" stroke-width="1.5" opacity="0.4"/>
  <line x1="574" y1="103" x2="572" y2="148" stroke="{primary}" stroke-width="1.5" opacity="0.5"/>
  <g transform="translate(130, 200)"><ellipse cx="0" cy="100" rx="35" ry="25" fill="#e5e7eb" stroke="{secondary}" stroke-width="2"/><rect x="-25" y="60" width="50" height="45" rx="5" fill="#e5e7eb" stroke="{secondary}" stroke-width="2"/><rect x="-20" y="50" width="40" height="15" rx="8" fill="#d1d5db" stroke="{secondary}" stroke-width="2"/></g>
  <text x="400" y="370" text-anchor="middle" font-family="Arial, sans-serif" font-size="24" font-weight="700" fill="{primary}">Bathroom Renovations</text>
  <text x="400" y="400" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" fill="{secondary}">Complete fixture installation &amp; upgrades</text>
</svg>''',
        "photo-service-05.svg": f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">
  <defs><linearGradient id="bg5" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#fef9f0"/><stop offset="100%" stop-color="{accent}" stop-opacity="0.1"/></linearGradient></defs>
  <rect width="800" height="500" fill="url(#bg5)"/>
  <circle cx="400" cy="160" r="90" fill="{primary}"/>
  <circle cx="400" cy="160" r="80" fill="none" stroke="{accent}" stroke-width="3" stroke-dasharray="8 4"/>
  <text x="400" y="145" text-anchor="middle" font-family="Arial, sans-serif" font-size="36" font-weight="900" fill="#fff">24/7</text>
  <text x="400" y="175" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" font-weight="600" fill="{accent}">EMERGENCY</text>
  <g transform="translate(280, 280)"><rect x="-20" y="-25" width="40" height="50" rx="8" fill="{primary}"/><rect x="-14" y="-18" width="28" height="30" rx="3" fill="#4a5568"/><circle cx="0" cy="18" r="5" fill="{secondary}"/></g>
  <text x="280" y="330" text-anchor="middle" font-family="Arial" font-size="14" font-weight="600" fill="{primary}">Call Anytime</text>
  <g transform="translate(400, 290)"><circle cx="0" cy="0" r="25" fill="#fff" stroke="{primary}" stroke-width="3"/><line x1="0" y1="0" x2="0" y2="-15" stroke="{primary}" stroke-width="3" stroke-linecap="round"/><line x1="0" y1="0" x2="10" y2="5" stroke="{accent}" stroke-width="2.5" stroke-linecap="round"/><circle cx="0" cy="0" r="3" fill="{primary}"/></g>
  <text x="400" y="340" text-anchor="middle" font-family="Arial" font-size="14" font-weight="600" fill="{primary}">Fast Response</text>
  <g transform="translate(520, 275)"><path d="M0 -30 L20 -15 L20 10 Q20 30 0 40 Q-20 30 -20 10 L-20 -15Z" fill="{accent}" opacity="0.9"/><path d="M-8 5 L-2 12 L10 -5" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>
  <text x="520" y="340" text-anchor="middle" font-family="Arial" font-size="14" font-weight="600" fill="{primary}">Guaranteed</text>
  <text x="400" y="410" text-anchor="middle" font-family="Arial, sans-serif" font-size="24" font-weight="700" fill="{primary}">Emergency Plumbing Service</text>
  <text x="400" y="440" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" fill="{secondary}">We are here when you need us most</text>
</svg>''',
    }

    generated = []
    for filename, svg_content in illustrations.items():
        fpath = img_dir / filename
        fpath.write_text(svg_content, encoding="utf-8")
        generated.append(filename)
    return generated


def download_logo(web_data: dict, business_data: dict, palette: dict, project_dir: Path) -> str:
    img_dir = project_dir / "assets" / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    logo_path = img_dir / "logo.png"

    if logo_path.exists():
        console.print("[green]Logo already exists[/green]")
        return "assets/images/logo.png"

    logo_url = web_data.get("logo_url", "")
    if logo_url:
        try:
            resp = httpx.get(logo_url, timeout=15, follow_redirects=True)
            if resp.status_code == 200 and len(resp.content) > 500:
                ext = Path(urlparse(logo_url).path).suffix or ".png"
                fname = f"logo{ext}"
                fpath = img_dir / fname
                fpath.write_bytes(resp.content)
                console.print(f"[green]Downloaded logo from {logo_url}[/green]")
                return f"assets/images/{fname}"
        except Exception:
            pass

    name = business_data.get("name", "Site")
    primary = palette.get("primary", "#333333")
    accent = palette.get("accent", "#D4A574")
    initials = "".join(w[0].upper() for w in name.split()[:3])
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 60" width="200" height="60">
  <rect width="200" height="60" rx="8" fill="{primary}"/>
  <text x="100" y="38" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="28" font-weight="700" fill="#fff">{initials}</text>
  <line x1="0" y1="56" x2="200" y2="56" stroke="{accent}" stroke-width="4"/>
</svg>'''
    svg_path = img_dir / "logo.svg"
    svg_path.write_text(svg, encoding="utf-8")
    console.print(f"[green]Generated SVG logo with initials '{initials}'[/green]")
    return "assets/images/logo.svg"


# ---------------------------------------------------------------------------
# Module 5: Color palette extraction
# ---------------------------------------------------------------------------

def generate_palette_from_mood(mood: str, business_name: str, project_dir: Path) -> dict:
    cache_path = project_dir / "data" / "palette.json"
    if cache_path.exists():
        console.print("[green]Cached palette found[/green]")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    client = get_anthropic_client()
    if not client:
        return {}

    prompt = f"""Generate a 5-color website palette for a business called "{business_name}".

The user described the desired mood/feeling as: "{mood}"

Return ONLY valid JSON with these exact keys:
- "primary": main brand color (hex) — used for header, nav, section headings
- "secondary": supporting color (hex) — used for subtle backgrounds, borders
- "accent": highlight/CTA color (hex) — used for buttons, links, active states
- "background": page background color (hex) — usually light/white
- "text": main text color (hex) — usually dark

The colors must work well together, be accessible (sufficient contrast between text and background), and evoke the described mood. No markdown fences, no explanation — just the JSON object."""

    console.print(f"[cyan]Generating palette from mood: '{mood}'...[/cyan]")
    resp = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=512,
        messages=[{"role": "user", "content": prompt}],
    )
    text = resp.content[0].text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        palette = json.loads(text)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(palette, indent=2), encoding="utf-8")

        table = Table(title=f"AI-Generated Palette (mood: {mood})")
        table.add_column("Role")
        table.add_column("Color")
        for role, color in palette.items():
            table.add_row(role, f"[{color}]{color}[/{color}]")
        console.print(table)
        return palette
    except json.JSONDecodeError:
        console.print("[red]Failed to parse AI palette. Using defaults.[/red]")
        return {}


def extract_palette(screenshot_path: Path, project_dir: Path, mood: str = "", business_name: str = "") -> dict:
    # Priority 1: mood description -> AI-generated palette
    if mood:
        palette = generate_palette_from_mood(mood, business_name, project_dir)
        if palette:
            return palette

    # Priority 2: reference screenshot -> colorthief extraction
    if screenshot_path and screenshot_path.exists():
        console.print("\n[cyan]Extracting color palette from reference screenshot...[/cyan]")
        ct = ColorThief(str(screenshot_path))
        colors = ct.get_palette(color_count=5, quality=5)

        sorted_colors = sorted(colors, key=lambda c: luminance(*c))

        classified = {}
        classified["text"] = rgb_to_hex(*sorted_colors[0])
        classified["background"] = rgb_to_hex(*sorted_colors[-1])

        mid = sorted_colors[1:-1]
        mid.sort(key=lambda c: saturation(*c), reverse=True)
        classified["accent"] = rgb_to_hex(*mid[0]) if mid else "#e74c3c"
        classified["primary"] = rgb_to_hex(*mid[1]) if len(mid) > 1 else "#2c3e50"
        classified["secondary"] = rgb_to_hex(*mid[2]) if len(mid) > 2 else "#34495e"

        (project_dir / "data").mkdir(parents=True, exist_ok=True)
        palette_path = project_dir / "data" / "palette.json"
        palette_path.write_text(json.dumps(classified, indent=2), encoding="utf-8")

        table = Table(title="Extracted Palette")
        table.add_column("Role")
        table.add_column("Color")
        for role, color in classified.items():
            table.add_row(role, f"[{color}]{color}[/{color}]")
        console.print(table)

        return classified

    # Priority 3: defaults
    console.print("[yellow]No screenshot or mood — using default palette.[/yellow]")
    palette = {
        "primary": "#2c3e50",
        "secondary": "#34495e",
        "accent": "#e74c3c",
        "background": "#ffffff",
        "text": "#2c3e50",
    }
    (project_dir / "data").mkdir(parents=True, exist_ok=True)
    (project_dir / "data" / "palette.json").write_text(json.dumps(palette, indent=2), encoding="utf-8")
    return palette


# ---------------------------------------------------------------------------
# Module 5b: AI copy generation
# ---------------------------------------------------------------------------

CATEGORY_LABELS = {
    "car_repair": "Auto Repair",
    "car_dealer": "Car Dealership",
    "car_wash": "Car Wash",
    "gas_station": "Gas Station",
    "parking": "Parking",
    "restaurant": "Restaurant",
    "cafe": "Cafe",
    "bar": "Bar",
    "bakery": "Bakery",
    "beauty_salon": "Beauty Salon",
    "hair_care": "Hair Care",
    "spa": "Spa",
    "gym": "Gym",
    "dentist": "Dentist",
    "doctor": "Doctor",
    "hospital": "Hospital",
    "pharmacy": "Pharmacy",
    "veterinary_care": "Veterinary Care",
    "lawyer": "Legal Services",
    "accounting": "Accounting",
    "real_estate_agency": "Real Estate",
    "insurance_agency": "Insurance",
    "bank": "Banking",
    "store": "Retail Store",
    "clothing_store": "Clothing Store",
    "electronics_store": "Electronics Store",
    "furniture_store": "Furniture Store",
    "grocery_or_supermarket": "Grocery Store",
    "hardware_store": "Hardware Store",
    "home_goods_store": "Home Goods",
    "jewelry_store": "Jewelry Store",
    "pet_store": "Pet Store",
    "shoe_store": "Shoe Store",
    "shopping_mall": "Shopping Mall",
    "lodging": "Hotel / Lodging",
    "travel_agency": "Travel Agency",
    "school": "School",
    "university": "University",
    "library": "Library",
    "church": "Church",
    "mosque": "Mosque",
    "synagogue": "Synagogue",
    "plumber": "Plumbing",
    "electrician": "Electrical Services",
    "roofing_contractor": "Roofing",
    "painter": "Painting",
    "moving_company": "Moving Services",
    "locksmith": "Locksmith",
    "laundry": "Laundry",
    "florist": "Florist",
}


def get_anthropic_client():
    env = load_env()
    api_key = env.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        api_key = Prompt.ask("Anthropic API key")
        if not api_key.strip():
            console.print("[red]No Anthropic API key provided.[/red]")
            return None
        save_env_key("ANTHROPIC_API_KEY", api_key.strip())
    return anthropic.Anthropic(api_key=api_key)


def generate_ai_copy(business_data: dict, web_data: dict, default_lang: str, project_dir: Path) -> dict:
    cache_path = project_dir / "data" / "ai_copy.json"
    if cache_path.exists():
        console.print("[green]Cached AI copy found[/green]")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    client = get_anthropic_client()
    if not client:
        return {}

    name = business_data.get("name", "")
    address = business_data.get("address", "")
    phone = business_data.get("phone", "")
    rating = business_data.get("rating")
    review_count = business_data.get("review_count")
    categories = business_data.get("categories", [])
    hours = business_data.get("hours", [])
    headings = web_data.get("headings", [])
    meta_desc = web_data.get("meta_description", "")

    cat_labels = [CATEGORY_LABELS.get(c, c.replace("_", " ").title()) for c in categories if c not in ("establishment", "point_of_interest")]

    prompt = f"""Generate website copy for a local business. Return ONLY valid JSON with these exact keys.

Business info:
- Name: {name}
- Address: {address}
- Phone: {phone}
- Categories: {', '.join(cat_labels) if cat_labels else 'Local Business'}
- Rating: {rating}/5 ({review_count} reviews)
- Hours: {'; '.join(hours[:3])}...
- Website headings found: {', '.join(headings[:10]) if headings else 'None'}
- Website meta description: {meta_desc or 'None'}

Write in {default_lang} language. JSON keys:
- "hero_tagline": one punchy tagline (under 12 words)
- "about_text": 2-3 sentence about paragraph, professional tone, mention location and specialty
- "meta_description": SEO meta description (under 160 chars)
- "services": array of 4-8 service objects, each with "name" and "description" (1 sentence). Infer realistic services from the business category. If website headings exist, use those as service names.
- "cta_text": a short call-to-action (e.g. "Book your appointment today")

Return ONLY the JSON object, no markdown fences, no explanation."""

    console.print("[cyan]Generating website copy with AI...[/cyan]")
    resp = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )
    text = resp.content[0].text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        copy = json.loads(text)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(copy, indent=2, ensure_ascii=False), encoding="utf-8")
        console.print(f"[green]AI copy generated: {len(copy.get('services', []))} services[/green]")
        return copy
    except json.JSONDecodeError:
        console.print("[red]Failed to parse AI copy. Continuing without it.[/red]")
        return {}


# ---------------------------------------------------------------------------
# Module 6: Translation
# ---------------------------------------------------------------------------

UI_LABELS = {
    "en": {
        "nav_home": "Home", "nav_about": "About", "nav_services": "Services",
        "nav_gallery": "Gallery", "nav_reviews": "Reviews", "nav_hours": "Hours",
        "nav_contact": "Contact", "section_about": "About Us",
        "section_services": "Our Services", "section_reviews": "Customer Reviews",
        "section_gallery": "Photo Gallery", "section_hours": "Opening Hours",
        "section_contact": "Contact Us", "footer_photos": "Photos via Google",
    },
    "fr": {
        "nav_home": "Accueil", "nav_about": "À propos", "nav_services": "Services",
        "nav_gallery": "Galerie", "nav_reviews": "Avis", "nav_hours": "Horaires",
        "nav_contact": "Contact", "section_about": "À propos de nous",
        "section_services": "Nos services", "section_reviews": "Avis clients",
        "section_gallery": "Galerie photos", "section_hours": "Horaires d'ouverture",
        "section_contact": "Contactez-nous", "footer_photos": "Photos via Google",
    },
    "pt": {
        "nav_home": "Início", "nav_about": "Sobre", "nav_services": "Serviços",
        "nav_gallery": "Galeria", "nav_reviews": "Avaliações", "nav_hours": "Horário",
        "nav_contact": "Contato", "section_about": "Sobre nós",
        "section_services": "Nossos serviços", "section_reviews": "Avaliações de clientes",
        "section_gallery": "Galeria de fotos", "section_hours": "Horário de funcionamento",
        "section_contact": "Fale conosco", "footer_photos": "Fotos via Google",
    },
    "es": {
        "nav_home": "Inicio", "nav_about": "Acerca de", "nav_services": "Servicios",
        "nav_gallery": "Galería", "nav_reviews": "Reseñas", "nav_hours": "Horario",
        "nav_contact": "Contacto", "section_about": "Sobre nosotros",
        "section_services": "Nuestros servicios", "section_reviews": "Reseñas de clientes",
        "section_gallery": "Galería de fotos", "section_hours": "Horario de atención",
        "section_contact": "Contáctenos", "footer_photos": "Fotos vía Google",
    },
}


def collect_translatable_strings(business_data: dict, web_data: dict, ai_copy: dict = None, default_lang: str = "en") -> dict:
    if ai_copy is None:
        ai_copy = {}

    strings = {}
    strings["business_name"] = business_data.get("name", "")
    strings["address"] = business_data.get("address", "")
    strings["phone"] = business_data.get("phone", "")
    strings["meta_description"] = ai_copy.get("meta_description") or web_data.get("meta_description", "")
    strings["og_title"] = web_data.get("og_title", "") or business_data.get("name", "")

    # Services: prefer AI-generated, fall back to website headings, then categories
    services = ai_copy.get("services", [])
    if services:
        for i, svc in enumerate(services):
            strings[f"heading_{i}"] = svc.get("name", "")
            strings[f"service_desc_{i}"] = svc.get("description", "")
    else:
        headings = web_data.get("headings", [])
        if headings:
            for i, h in enumerate(headings[:10]):
                strings[f"heading_{i}"] = h
        else:
            categories = business_data.get("categories", [])
            for i, c in enumerate(categories):
                if c not in ("establishment", "point_of_interest"):
                    label = CATEGORY_LABELS.get(c, c.replace("_", " ").title())
                    strings[f"heading_{i}"] = label

    hours = business_data.get("hours", [])
    for i, h in enumerate(hours):
        strings[f"hours_{i}"] = h

    # About text
    strings["about_text"] = ai_copy.get("about_text", "")

    # CTA
    strings["cta_text"] = ai_copy.get("cta_text", "")

    # Reviews
    reviews = business_data.get("reviews", [])
    for i, rev in enumerate(reviews):
        strings[f"review_text_{i}"] = rev.get("text", "")
        strings[f"review_author_{i}"] = rev.get("author", "")
        strings[f"review_rating_{i}"] = str(rev.get("rating", 5))
        strings[f"review_time_{i}"] = rev.get("time", "")

    # UI strings — use the default language labels; fall back to English
    labels = UI_LABELS.get(default_lang, UI_LABELS["en"])
    for key, value in labels.items():
        strings[key] = value
    strings["hero_tagline"] = ai_copy.get("hero_tagline") or web_data.get("meta_description", "") or f"Welcome to {business_data.get('name', '')}"

    return strings


def translate_strings(strings: dict, source_lang: str, target_lang: str, model: str) -> dict:
    client = get_anthropic_client()
    if not client:
        return strings

    payload = json.dumps(strings, indent=2, ensure_ascii=False)
    prompt = (
        f"Translate the following JSON values from {source_lang} to {target_lang}. "
        f"Keep the JSON keys exactly the same. Return only valid JSON, no explanation.\n\n{payload}"
    )

    console.print(f"[cyan]Translating to {target_lang} using {model}...[/cyan]")
    resp = client.messages.create(
        model=model,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    text = resp.content[0].text.strip()
    # Extract JSON from response
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        console.print(f"[red]Translation parse error for {target_lang}. Using source strings.[/red]")
        return strings


def run_translations(business_data: dict, web_data: dict, languages: list, project_dir: Path, ai_copy: dict = None) -> dict:
    i18n_dir = project_dir / "data" / "i18n"
    i18n_dir.mkdir(parents=True, exist_ok=True)

    source_lang = languages[0]
    strings = collect_translatable_strings(business_data, web_data, ai_copy, default_lang=source_lang)

    # Save source language strings
    source_path = i18n_dir / f"{source_lang}.json"
    source_path.write_text(json.dumps(strings, indent=2, ensure_ascii=False), encoding="utf-8")

    all_translations = {source_lang: strings}

    if len(languages) > 1:
        model_input = "claude-haiku-4-5-20251001"
        for lang in languages[1:]:
            cache_path = i18n_dir / f"{lang}.json"
            if cache_path.exists():
                console.print(f"[green]Cached translation found for {lang}[/green]")
                all_translations[lang] = json.loads(cache_path.read_text(encoding="utf-8"))
                continue
            translated = translate_strings(strings, source_lang, lang, model_input)
            if lang in UI_LABELS:
                translated.update(UI_LABELS[lang])
            cache_path.write_text(json.dumps(translated, indent=2, ensure_ascii=False), encoding="utf-8")
            all_translations[lang] = translated

    return all_translations


# ---------------------------------------------------------------------------
# Module 7: Site generation
# ---------------------------------------------------------------------------

def create_templates(template_dir: Path):
    template_dir.mkdir(parents=True, exist_ok=True)

    base_html = r"""<!DOCTYPE html>
<html lang="{{ lang }}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ strings.get('business_name', '') }} — {{ strings.get('og_title', '') }}</title>
    <meta name="description" content="{{ strings.get('meta_description', '') }}">
    <meta property="og:title" content="{{ strings.get('og_title', strings.get('business_name', '')) }}">
    <meta property="og:description" content="{{ strings.get('meta_description', '') }}">
    {% if og_image %}<meta property="og:image" content="{{ og_image }}">{% endif %}
    {% for alt_lang in languages %}
    <link rel="alternate" hreflang="{{ alt_lang }}" href="{{ lang_urls[alt_lang] }}">
    {% endfor %}
    <link rel="stylesheet" href="{{ css_path }}">
    <script type="application/ld+json">
    {
        "@context": "https://schema.org",
        "@type": "LocalBusiness",
        "name": "{{ business.get('name', '') }}",
        "address": "{{ business.get('address', '') }}",
        {% if business.get('phone') %}"telephone": "{{ business.phone }}",{% endif %}
        {% if business.get('rating') %}"aggregateRating": {"@type": "AggregateRating", "ratingValue": "{{ business.rating }}", "reviewCount": "{{ business.get('review_count', 0) }}"},{% endif %}
        {% if business.get('lat') %}"geo": {"@type": "GeoCoordinates", "latitude": {{ business.lat }}, "longitude": {{ business.lng }}},{% endif %}
        "url": "{{ site_url }}"
    }
    </script>
</head>
<body>
    <header>
        <nav>
            <div class="logo">
                {% if logo_path %}<a href="index.html"><img src="{{ logo_path }}" alt="{{ strings.get('business_name', '') }}"></a>{% else %}<a href="index.html">{{ strings.get('business_name', '') }}</a>{% endif %}
            </div>
            <ul class="nav-links">
                <li><a href="#about">{{ strings.get('nav_about', 'About') }}</a></li>
                <li><a href="#services">{{ strings.get('nav_services', 'Services') }}</a></li>
                <li><a href="#reviews">{{ strings.get('nav_reviews', 'Reviews') }}</a></li>
                <li><a href="#gallery">{{ strings.get('nav_gallery', 'Gallery') }}</a></li>
                <li><a href="#hours">{{ strings.get('nav_hours', 'Hours') }}</a></li>
                <li><a href="#contact">{{ strings.get('nav_contact', 'Contact') }}</a></li>
            </ul>
            <div class="lang-switcher">
                {% for alt_lang in languages %}
                <a href="{{ lang_urls[alt_lang] }}" {% if alt_lang == lang %}class="active"{% endif %}>{{ alt_lang|upper }}</a>
                {% endfor %}
            </div>
            <button class="menu-toggle" aria-label="Menu">&#9776;</button>
        </nav>
    </header>

    <section class="hero" {% if hero_image %}style="background-image: url('{{ hero_image }}')"{% endif %}>
        <div class="hero-overlay">
            <h1>{{ strings.get('business_name', '') }}</h1>
            <p>{{ strings.get('hero_tagline', '') }}</p>
        </div>
    </section>

    <section id="about" class="section">
        <h2>{{ strings.get('section_about', 'About Us') }}</h2>
        {% if strings.get('about_text') %}
        <p>{{ strings.about_text }}</p>
        {% elif strings.get('meta_description') %}
        <p>{{ strings.meta_description }}</p>
        {% endif %}
        {% if strings.get('cta_text') %}
        <p class="cta">{{ strings.cta_text }}</p>
        {% endif %}
    </section>

    <section id="services" class="section alt">
        <h2>{{ strings.get('section_services', 'Our Services') }}</h2>
        <div class="services-grid">
            {% for key, val in strings.items() %}
            {% if key.startswith('heading_') and val %}
            <div class="service-card">
                <h3>{{ val }}</h3>
                {% set desc_key = 'service_desc_' + key.split('_')[1] %}
                {% if strings.get(desc_key) %}
                <p>{{ strings[desc_key] }}</p>
                {% endif %}
            </div>
            {% endif %}
            {% endfor %}
        </div>
    </section>

    {% set has_reviews = strings.get('review_text_0', '') %}
    {% if has_reviews %}
    <section id="reviews" class="section">
        <h2>{{ strings.get('section_reviews', 'Customer Reviews') }}</h2>
        {% if business.get('rating') %}
        <div class="rating-summary">
            <span class="stars">{% for i in range(business.rating|int) %}&#9733;{% endfor %}{% for i in range(5 - business.rating|int) %}&#9734;{% endfor %}</span>
            <span class="rating-text">{{ business.rating }}/5 ({{ business.get('review_count', 0) }} reviews)</span>
        </div>
        {% endif %}
        <div class="reviews-grid">
            {% for key, val in strings.items() %}
            {% if key.startswith('review_text_') and val %}
            {% set idx = key.split('_')[2] %}
            <div class="review-card">
                <div class="review-stars">{% for i in range(strings.get('review_rating_' + idx, '5')|int) %}&#9733;{% endfor %}</div>
                <p class="review-text">"{{ val }}"</p>
                <p class="review-author">-- {{ strings.get('review_author_' + idx, '') }} <span class="review-time">{{ strings.get('review_time_' + idx, '') }}</span></p>
            </div>
            {% endif %}
            {% endfor %}
        </div>
    </section>
    {% endif %}

    <section id="gallery" class="section alt">
        <h2>{{ strings.get('section_gallery', 'Photo Gallery') }}</h2>
        <div class="gallery-grid">
            {% for img in images %}
            <div class="gallery-item" onclick="openLightbox('{{ img_base }}{{ img.local }}')">
                <img src="{{ img_base }}{{ img.local }}" alt="{{ img.alt }}" loading="lazy">
            </div>
            {% endfor %}
        </div>
    </section>

    <section id="hours" class="section alt">
        <h2>{{ strings.get('section_hours', 'Opening Hours') }}</h2>
        <ul class="hours-list">
            {% for key, val in strings.items() %}
            {% if key.startswith('hours_') and val %}
            <li>{{ val }}</li>
            {% endif %}
            {% endfor %}
        </ul>
    </section>

    <section id="contact" class="section">
        <h2>{{ strings.get('section_contact', 'Contact Us') }}</h2>
        <div class="contact-info">
            {% if strings.get('address') %}<p><strong>&#128205;</strong> {{ strings.address }}</p>{% endif %}
            {% if strings.get('phone') %}<p><strong>&#128222;</strong> {{ strings.phone }}</p>{% endif %}
            {% for email in emails %}
            <p><strong>&#9993;</strong> <a href="mailto:{{ email }}">{{ email }}</a></p>
            {% endfor %}
        </div>
        {% if business.get('lat') and business.get('lng') %}
        <div class="map-embed">
            <iframe
                src="https://www.google.com/maps?q={{ business.lat }},{{ business.lng }}&output=embed"
                width="100%" height="350" style="border:0;" allowfullscreen loading="lazy">
            </iframe>
        </div>
        {% endif %}
    </section>

    <footer>
        <div class="social-links">
            {% if social.get('facebook') %}<a href="{{ social.facebook }}" target="_blank" rel="noopener" aria-label="Facebook"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M18 2h-3a5 5 0 00-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 011-1h3z"/></svg></a>{% endif %}
            {% if social.get('instagram') %}<a href="{{ social.instagram }}" target="_blank" rel="noopener" aria-label="Instagram"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="20" rx="5"/><path d="M16 11.37A4 4 0 1112.63 8 4 4 0 0116 11.37z"/><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"/></svg></a>{% endif %}
            {% if social.get('tiktok') %}<a href="{{ social.tiktok }}" target="_blank" rel="noopener" aria-label="TikTok"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M19.59 6.69a4.83 4.83 0 01-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 01-2.88 2.5 2.89 2.89 0 01-2.89-2.89 2.89 2.89 0 012.89-2.89c.28 0 .54.04.79.1v-3.5a6.37 6.37 0 00-.79-.05A6.34 6.34 0 003.15 15.2a6.34 6.34 0 006.34 6.34 6.34 6.34 0 006.34-6.34V9.26a8.26 8.26 0 004.76 1.5V7.33a4.85 4.85 0 01-1-.64z"/></svg></a>{% endif %}
            {% if social.get('youtube') %}<a href="{{ social.youtube }}" target="_blank" rel="noopener" aria-label="YouTube"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M23.5 6.19a3.02 3.02 0 00-2.12-2.14C19.54 3.5 12 3.5 12 3.5s-7.54 0-9.38.55A3.02 3.02 0 00.5 6.19 31.64 31.64 0 000 12a31.64 31.64 0 00.5 5.81 3.02 3.02 0 002.12 2.14c1.84.55 9.38.55 9.38.55s7.54 0 9.38-.55a3.02 3.02 0 002.12-2.14A31.64 31.64 0 0024 12a31.64 31.64 0 00-.5-5.81zM9.55 15.57V8.43L15.82 12l-6.27 3.57z"/></svg></a>{% endif %}
            {% if social.get('linkedin') %}<a href="{{ social.linkedin }}" target="_blank" rel="noopener" aria-label="LinkedIn"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M20.45 20.45h-3.55v-5.57c0-1.33-.02-3.04-1.85-3.04-1.85 0-2.14 1.45-2.14 2.94v5.67H9.36V9h3.41v1.56h.05a3.74 3.74 0 013.37-1.85c3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 110-4.13 2.06 2.06 0 010 4.13zM7.12 20.45H3.56V9h3.56v11.45zM22.22 0H1.77A1.75 1.75 0 000 1.73v20.54A1.75 1.75 0 001.77 24h20.45A1.75 1.75 0 0024 22.27V1.73A1.75 1.75 0 0022.22 0z"/></svg></a>{% endif %}
            {% if social.get('twitter') %}<a href="{{ social.twitter }}" target="_blank" rel="noopener" aria-label="X/Twitter"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg></a>{% endif %}
            {% if social.get('whatsapp') %}<a href="{{ social.whatsapp }}" target="_blank" rel="noopener" aria-label="WhatsApp"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path d="M17.47 14.38c-.29-.15-1.72-.85-1.99-.95-.27-.1-.46-.15-.66.15-.2.29-.76.95-.93 1.14-.17.2-.34.22-.63.07-.29-.15-1.24-.46-2.36-1.46-.87-.78-1.46-1.74-1.63-2.03-.17-.29-.02-.45.13-.59.13-.13.29-.34.44-.51.15-.17.2-.29.3-.49.1-.2.05-.37-.02-.51-.07-.15-.66-1.58-.9-2.17-.24-.57-.48-.49-.66-.5h-.56a1.07 1.07 0 00-.78.37c-.27.29-1.02 1-1.02 2.43 0 1.44 1.04 2.83 1.19 3.02.15.2 2.05 3.13 4.97 4.39.69.3 1.23.48 1.65.61.7.22 1.33.19 1.83.12.56-.08 1.72-.7 1.96-1.38.24-.68.24-1.26.17-1.38-.07-.12-.27-.2-.56-.34zM12.05 21.5a9.37 9.37 0 01-4.78-1.31l-.34-.2-3.55.93.95-3.47-.23-.36A9.38 9.38 0 012.55 12a9.45 9.45 0 019.5-9.5 9.45 9.45 0 019.5 9.5 9.45 9.45 0 01-9.5 9.5zM12.05.5C5.74.5.55 5.69.55 12c0 2.03.53 4 1.53 5.74L.45 23.5l5.93-1.56A11.43 11.43 0 0012.05 23.5c6.31 0 11.5-5.19 11.5-11.5S18.36.5 12.05.5z"/></svg></a>{% endif %}
        </div>
        {% if google_attribution %}
        <p class="attribution">{{ strings.get('footer_photos', 'Photos via Google') }}</p>
        {% endif %}
        <p>&copy; {{ year }} {{ strings.get('business_name', '') }}</p>
    </footer>

    <div id="lightbox" class="lightbox" onclick="closeLightbox()">
        <img id="lightbox-img" src="" alt="">
    </div>

    <script>
        document.querySelector('.menu-toggle').addEventListener('click', function() {
            document.querySelector('.nav-links').classList.toggle('open');
        });
        function openLightbox(src) {
            document.getElementById('lightbox-img').src = src;
            document.getElementById('lightbox').classList.add('active');
        }
        function closeLightbox() {
            document.getElementById('lightbox').classList.remove('active');
        }
    </script>
</body>
</html>"""

    (template_dir / "index.html").write_text(base_html, encoding="utf-8")


def create_css(palette: dict, css_path: Path):
    css_path.parent.mkdir(parents=True, exist_ok=True)
    css = f"""/* Site Forge — auto-generated CSS */
:root {{
    --color-primary: {palette.get('primary', '#2c3e50')};
    --color-secondary: {palette.get('secondary', '#34495e')};
    --color-accent: {palette.get('accent', '#e74c3c')};
    --color-background: {palette.get('background', '#ffffff')};
    --color-text: {palette.get('text', '#2c3e50')};
}}

* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    color: var(--color-text);
    background: var(--color-background);
    line-height: 1.6;
}}

header {{
    background: var(--color-primary);
    position: sticky;
    top: 0;
    z-index: 100;
}}
nav {{
    max-width: 1200px;
    margin: 0 auto;
    padding: 1rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
}}
.logo {{
    color: #fff;
    font-size: 1.4rem;
    font-weight: 700;
}}
.logo a {{
    color: #fff;
    text-decoration: none;
}}
.logo img {{
    max-height: 48px;
    width: auto;
}}
.nav-links {{
    list-style: none;
    display: flex;
    gap: 1.5rem;
}}
.nav-links a {{
    color: #fff;
    text-decoration: none;
    opacity: 0.85;
    transition: opacity 0.2s;
}}
.nav-links a:hover {{ opacity: 1; }}
.lang-switcher {{
    display: flex;
    gap: 0.5rem;
}}
.lang-switcher a {{
    color: #fff;
    text-decoration: none;
    padding: 0.25rem 0.5rem;
    border: 1px solid rgba(255,255,255,0.4);
    border-radius: 4px;
    font-size: 0.85rem;
}}
.lang-switcher a.active {{
    background: var(--color-accent);
    border-color: var(--color-accent);
}}
.menu-toggle {{
    display: none;
    background: none;
    border: none;
    color: #fff;
    font-size: 1.5rem;
    cursor: pointer;
}}

.hero {{
    min-height: 60vh;
    background-size: cover;
    background-position: center;
    display: flex;
    align-items: center;
    justify-content: center;
    position: relative;
}}
.hero-overlay {{
    background: rgba(0,0,0,0.5);
    padding: 3rem;
    text-align: center;
    color: #fff;
    border-radius: 8px;
}}
.hero h1 {{ font-size: 2.5rem; margin-bottom: 0.5rem; }}
.hero p {{ font-size: 1.2rem; opacity: 0.9; }}

.section {{
    max-width: 1200px;
    margin: 0 auto;
    padding: 4rem 1.5rem;
}}
.section.alt {{ background: #f8f9fa; }}
.section.alt {{ max-width: 100%; }}
.section.alt > * {{ max-width: 1200px; margin-left: auto; margin-right: auto; }}
.section h2 {{
    font-size: 1.8rem;
    margin-bottom: 2rem;
    color: var(--color-primary);
    text-align: center;
}}

.services-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    gap: 1.5rem;
}}
.section p.cta {{
    text-align: center;
    font-weight: 600;
    color: var(--color-accent);
    font-size: 1.1rem;
    margin-top: 1.5rem;
}}
.service-card {{
    background: var(--color-background);
    padding: 1.5rem;
    border-radius: 8px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.08);
    text-align: center;
}}
.service-card h3 {{
    font-size: 1.1rem;
    font-weight: 600;
    margin-bottom: 0.5rem;
    color: var(--color-primary);
}}
.service-card p {{
    font-size: 0.95rem;
    opacity: 0.85;
    line-height: 1.5;
}}

.rating-summary {{
    text-align: center;
    margin-bottom: 2rem;
}}
.rating-summary .stars {{
    font-size: 1.5rem;
    color: #f5a623;
    margin-right: 0.5rem;
}}
.rating-summary .rating-text {{
    font-size: 1rem;
    opacity: 0.8;
}}
.reviews-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 1.5rem;
}}
.review-card {{
    background: var(--color-background);
    padding: 1.5rem;
    border-radius: 8px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.08);
    border-left: 4px solid var(--color-accent);
}}
.review-stars {{
    color: #f5a623;
    margin-bottom: 0.5rem;
}}
.review-text {{
    font-style: italic;
    line-height: 1.6;
    margin-bottom: 0.75rem;
}}
.review-author {{
    font-weight: 600;
    font-size: 0.9rem;
}}
.review-time {{
    font-weight: 400;
    opacity: 0.6;
    font-size: 0.85rem;
}}

.gallery-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 1rem;
}}
.gallery-item {{
    overflow: hidden;
    border-radius: 8px;
    cursor: pointer;
}}
.gallery-item img {{
    width: 100%;
    height: 200px;
    object-fit: cover;
    transition: transform 0.3s;
}}
.gallery-item:hover img {{ transform: scale(1.05); }}

.hours-list {{
    list-style: none;
    text-align: center;
}}
.hours-list li {{
    padding: 0.5rem 0;
    border-bottom: 1px solid #eee;
}}

.contact-info {{
    text-align: center;
    margin-bottom: 2rem;
}}
.contact-info p {{ margin: 0.5rem 0; }}
.contact-info a {{ color: var(--color-accent); }}

.map-embed {{
    border-radius: 8px;
    overflow: hidden;
}}

footer {{
    background: var(--color-primary);
    color: #fff;
    text-align: center;
    padding: 2rem 1rem;
}}
.social-links {{
    display: flex;
    justify-content: center;
    gap: 1.5rem;
    margin-bottom: 1.5rem;
}}
.social-links a {{
    color: #fff;
    text-decoration: none;
    opacity: 0.8;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 40px;
    height: 40px;
    border: 1px solid rgba(255,255,255,0.3);
    border-radius: 50%;
    transition: opacity 0.2s, background 0.2s;
}}
.social-links a:hover {{ opacity: 1; background: rgba(255,255,255,0.15); }}
.social-links svg {{ width: 18px; height: 18px; }}
.attribution {{ font-size: 0.8rem; opacity: 0.6; margin-bottom: 0.5rem; }}

.lightbox {{
    display: none;
    position: fixed;
    inset: 0;
    background: rgba(0,0,0,0.9);
    z-index: 1000;
    align-items: center;
    justify-content: center;
    cursor: pointer;
}}
.lightbox.active {{ display: flex; }}
.lightbox img {{
    max-width: 90%;
    max-height: 90vh;
    border-radius: 8px;
}}

@media (max-width: 768px) {{
    .nav-links {{
        display: none;
        position: absolute;
        top: 100%;
        left: 0;
        right: 0;
        background: var(--color-primary);
        flex-direction: column;
        padding: 1rem;
        gap: 0.5rem;
    }}
    .nav-links.open {{ display: flex; }}
    .menu-toggle {{ display: block; }}
    .hero h1 {{ font-size: 1.8rem; }}
    .hero-overlay {{ padding: 1.5rem; }}
}}
"""
    css_path.write_text(css, encoding="utf-8")


def generate_site(
    business_data: dict,
    web_data: dict,
    translations: dict,
    palette: dict,
    images: list,
    languages: list,
    domain: str,
    project_dir: Path,
    logo_path: str = "",
):
    import datetime

    console.print("\n[cyan]Generating static site...[/cyan]")
    template_dir = SCRIPT_DIR / "templates"
    create_templates(template_dir)

    site_dir = project_dir / "site"
    site_dir.mkdir(parents=True, exist_ok=True)

    css_path = site_dir / "assets" / "css" / "style.css"
    create_css(palette, css_path)

    # Copy images to site
    src_imgs = project_dir / "assets" / "images"
    dest_imgs = site_dir / "assets" / "images"
    dest_imgs.mkdir(parents=True, exist_ok=True)
    import shutil
    for img_file in src_imgs.glob("photo-*"):
        shutil.copy2(img_file, dest_imgs / img_file.name)
    for logo_file in src_imgs.glob("logo.*"):
        shutil.copy2(logo_file, dest_imgs / logo_file.name)

    env = Environment(loader=FileSystemLoader(str(template_dir)))
    template = env.get_template("index.html")

    default_lang = languages[0]
    google_attribution = business_data.get("source") == "google_places"
    social = web_data.get("social", {})
    emails = web_data.get("emails", [])
    og_image = web_data.get("og_image", "")

    hero_image = ""
    if images:
        hero_image = f"assets/images/{images[0]['local']}"

    for lang in languages:
        if lang == default_lang:
            output_dir = site_dir
            css_rel = "assets/css/style.css"
            img_base = "assets/images/"
        else:
            output_dir = site_dir / lang
            output_dir.mkdir(parents=True, exist_ok=True)
            css_rel = "../assets/css/style.css"
            img_base = "../assets/images/"

        lang_urls = {}
        for l in languages:
            if l == default_lang:
                lang_urls[l] = "/" if lang != default_lang else "index.html"
            else:
                lang_urls[l] = f"/{l}/" if lang == default_lang else f"../{l}/index.html"

        hero_img_path = img_base + images[0]["local"] if images else ""

        lang_logo = ""
        if logo_path:
            logo_fname = Path(logo_path).name
            lang_logo = f"assets/images/{logo_fname}" if lang == default_lang else f"../assets/images/{logo_fname}"

        strings = translations.get(lang, translations.get(default_lang, {}))
        html = template.render(
            lang=lang,
            languages=languages,
            strings=strings,
            business=business_data,
            social=social,
            emails=emails,
            images=images,
            og_image=og_image,
            css_path=css_rel,
            img_base=img_base,
            hero_image=hero_img_path,
            logo_path=lang_logo,
            lang_urls=lang_urls,
            google_attribution=google_attribution,
            site_url=f"https://{domain}",
            year=datetime.datetime.now().year,
        )

        (output_dir / "index.html").write_text(html, encoding="utf-8")
        console.print(f"  [green]Generated {lang} -> {output_dir / 'index.html'}[/green]")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Site Forge — generate multilingual static business websites")
    parser.add_argument("--dry-run", action="store_true", help="Scrape data only, skip site generation")
    parser.add_argument("--regenerate", action="store_true", help="Rebuild from cached business.json, skip scraping")
    parser.add_argument("--config", type=str, help="Path to JSON config file for non-interactive mode")
    args = parser.parse_args()

    config = None
    if args.config:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))

    inputs = gather_inputs(config)
    project_dir = inputs["project_dir"]

    data_dir = project_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    business_data = {}
    web_data = {}
    images = []

    if args.regenerate:
        biz_path = data_dir / "business.json"
        if not biz_path.exists():
            console.print("[red]No cached business.json found. Run without --regenerate first.[/red]")
            sys.exit(1)
        cached = json.loads(biz_path.read_text(encoding="utf-8"))
        business_data = cached.get("business", {})
        web_data = cached.get("web", {})
        images_path = project_dir / "assets" / "images" / "images.json"
        if images_path.exists():
            images = json.loads(images_path.read_text(encoding="utf-8"))
        console.print("[green]Loaded cached data.[/green]")
    else:
        # Data collection
        if inputs["use_google"]:
            business_data = fetch_google_places(inputs["business_query"], inputs["google_key"])
        else:
            business_data = manual_business_input()

        website_url = business_data.get("website", "")
        if not website_url and not config:
            website_url = Prompt.ask("Business website URL (optional)", default="")
            if website_url:
                business_data["website"] = website_url

        web_data = scrape_business_website(website_url)

        # Merge emails from web scrape into business data
        if web_data.get("emails"):
            business_data.setdefault("emails", [])
            business_data["emails"] = list(set(business_data.get("emails", []) + web_data["emails"]))

        # Download images
        images = download_images(business_data, web_data, project_dir, inputs.get("google_key", ""))

        # Save raw data
        raw_dump = {"business": business_data, "web": web_data}
        (data_dir / "business.json").write_text(
            json.dumps(raw_dump, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
        )
        console.print("[green]Raw data saved to business.json[/green]")

    # Palette extraction
    palette = extract_palette(
        inputs.get("screenshot_path"),
        project_dir,
        mood=inputs.get("mood_description", ""),
        business_name=business_data.get("name", inputs.get("business_query", "")),
    )

    if args.dry_run:
        console.print("\n[yellow]Dry run complete — site generation skipped.[/yellow]")
        return

    # AI copy generation
    ai_copy = generate_ai_copy(business_data, web_data, inputs["languages"][0], project_dir)

    # Clear cached translations so they pick up the new AI copy
    i18n_dir = project_dir / "data" / "i18n"
    if i18n_dir.exists():
        for f in i18n_dir.glob("*.json"):
            f.unlink()

    # Translation
    translations = run_translations(business_data, web_data, inputs["languages"], project_dir, ai_copy)

    # Add SVG service illustrations if fewer than 5 photos
    if len(images) < 5:
        img_dir = project_dir / "assets" / "images"
        svgs = generate_service_illustrations(palette, img_dir)
        for svg_file in svgs:
            images.append({"source": "generated", "local": svg_file, "alt": svg_file.replace(".svg", "").replace("-", " ").title()})
        manifest_path = img_dir / "images.json"
        manifest_path.write_text(json.dumps(images, indent=2, ensure_ascii=False), encoding="utf-8")
        console.print(f"[cyan]Added {len(svgs)} SVG service illustrations to complement {len(images) - len(svgs)} photos[/cyan]")

    # Logo
    logo_path = download_logo(web_data, business_data, palette, project_dir)

    # Generate site
    generate_site(
        business_data=business_data,
        web_data=web_data,
        translations=translations,
        palette=palette,
        images=images,
        languages=inputs["languages"],
        domain=inputs["domain"],
        project_dir=project_dir,
        logo_path=logo_path,
    )

    # Final summary
    site_dir = project_dir / "site"
    console.print(Panel(
        f"[bold green]Site generated successfully![/bold green]\n\n"
        f"Project: {project_dir}\n"
        f"Site:    {site_dir}\n\n"
        f"To preview:\n"
        f"  cd \"{site_dir}\"\n"
        f"  python -m http.server 8000",
        title="Site Forge Complete",
    ))


if __name__ == "__main__":
    main()
