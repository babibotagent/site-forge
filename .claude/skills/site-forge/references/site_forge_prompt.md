# Claude Code Prompt: Local Business Website Generator (v6)

> Paste the PROMPT section below into Claude Code. Edit freely to tune behavior, add fields, or change the tech stack.

---

## PROMPT

Build a Python CLI script called `site_forge.py` that generates multilingual static information websites for local businesses by scraping public data. The script must run interactively, prompting the user step by step.

**Global rules:**
- All projects are stored under `<PROJECTS_ROOT>/<subdomain>/`, where `PROJECTS_ROOT` is read from `.env`.
  - Default if unset: `C:\Users\denin\Documents\01 - Destino Final - Folders\01 - AI Projects\09 - website-developer`
  - On first run, if `PROJECTS_ROOT` is missing from `.env`, prompt the user once, confirm the default, and write the chosen value to `.env`.
- All code, comments, variable names, and CLI prompts must be in **English**, regardless of the languages selected for the generated website content.
- Minimize API cost wherever possible (Google Places and Anthropic): batch calls, cache aggressively, never re-fetch what's already on disk.
- If the user presses Enter on an optional question, skip it and continue.

### Interactive Inputs (in order)

1. **Domain & subdomain**
   - Ask for the full domain (e.g. `zynox.ca`) and subdomain (e.g. `bistro-lemonde`).
   - The subdomain becomes the project folder name under `PROJECTS_ROOT`.
   - Refuse to overwrite an existing folder unless the user confirms.

2. **Business name + location hint** (e.g. "Café Olimpico, Montreal") used as the search query.

3. **Languages** — Ask which languages the website will be written in. Accept a comma-separated list of ISO codes (e.g. `en,fr,pt,es`). The first one is the default language. Each language gets its own routed page (`/`, `/fr/`, `/pt/`, `/es/`).

4. **Color identity** — present three options:
   - **Option 1: Upload a screenshot** — check if one already exists in `<project>/assets/images/mimic/`. If found, confirm. Otherwise prompt for a file path (PNG/JPG), validate, and copy into the `mimic/` folder.
   - **Option 2: Describe a mood** — accept free-text describing the desired feeling/style (e.g. "photo studio, love, calm, tenderness, warm tones" or "industrial, bold, dark, modern"). The AI will generate a matching palette.
   - **Option 3: Skip** — use a neutral default palette.

### Data Collection Pipeline

For the business name provided:

1. **Google Places — opt-in**
   - Ask the user whether to use the Google Places API.
   - If **yes**, prompt for the `GOOGLE_PLACES_API_KEY` (write it to `.env`) and fetch: name, address, phone, website, hours, rating, review count, lat/lng, place categories, up to 10 place photos, and **reviews** (up to 5 — author name, rating, text, relative time).
   - If **no**, fall back to a manual interactive prompt: the script asks for each field one by one; pressing Enter skips it.
   - If the user says yes but provides no key, fail with a clear message explaining how to get one.

2. **Business website scraping** — if a website URL is available (from Places or manual entry), fetch with `httpx` + `BeautifulSoup` and extract:
   - Meta description, og:image, og:title
   - Email addresses (regex)
   - Social media links (Instagram, Facebook, TikTok, YouTube, LinkedIn, X/Twitter, WhatsApp)
   - Services/menu hints (h1, h2, h3 text)
   - Honor `robots.txt`.

3. **Image download** — save all Google Places photos and any og:image / hero images into `<project>/assets/images/` with sequential names (`photo-01.jpg`, etc.). Keep an `images.json` manifest with source URL + local path + alt text.

4. **Logo** — attempt to obtain a logo from the business website in this priority order:
   - Favicon / `<link rel="icon">` from the website HTML
   - CSS-targeted logo image (`.logo img`, `header img`, `.navbar-brand img`, `.site-logo img`)
   - Apple touch icon (`<link rel="apple-touch-icon">`)
   - If none found or no website available: **generate an SVG text logo** using the business name initials, the primary color as background, and the accent color as an underline.
   - Save to `<project>/assets/images/logo.svg` (or `.png`/`.ico` if downloaded).
   - Display the logo in the site header; link it to the homepage.

4. **Raw data dump** — write everything collected to `<project>/data/business.json` so the generation step can be re-run without re-scraping.

### Color Identity — two modes

The user chooses ONE of these approaches:

1. **Screenshot upload** — user provides a PNG/JPG of a website to mimic. Use `colorthief` to extract a 5-color palette, classify as `primary`, `secondary`, `accent`, `background`, `text` by luminance and saturation.
2. **Mood description** — user describes the feeling they want in free text (e.g. "photo studio, love, calm, tenderness, warm tones" or "modern tech startup, clean, bold, professional"). Use the Anthropic API (Claude Haiku) to generate a 5-color palette that evokes that mood, ensuring accessible contrast between text and background.

If neither is provided, fall back to a neutral default palette.

- Save the palette to `<project>/data/palette.json` and inject into the CSS as custom properties (`--color-primary`, etc.).
- Cache the palette — do not regenerate if `palette.json` already exists.

### AI Copy Generation

After data collection, use the Anthropic API (Claude Haiku) to generate website copy from the collected business data. This ensures sections are never empty, even when no business website is available to scrape.

- Send a single prompt with: business name, address, phone, Google Places categories, rating, review count, hours, and any scraped headings/meta descriptions.
- Generate in the **default language** (first in the languages list):
  - `hero_tagline`: one punchy tagline (under 12 words)
  - `about_text`: 2-3 sentence professional about paragraph mentioning location and specialty
  - `meta_description`: SEO meta description (under 160 chars)
  - `services`: array of 4-8 service objects with `name` and `description` (1 sentence each), inferred from business category. If website headings were scraped, use those as service names.
  - `cta_text`: a short call-to-action
- Cache the result in `<project>/data/ai_copy.json` and reuse on regeneration.
- Map Google Places `types` to human-readable service labels (e.g. `car_repair` -> "Auto Repair") using a lookup table, as fallback when AI generation is unavailable.
- The template should use `about_text` for the About section, `services[].name` + `services[].description` for service cards, and `cta_text` as an accent-colored CTA line.

### UI Labels — Full Localization

All UI elements (navigation links, section headings, footer text) MUST appear in the site's language, never in English (unless English is the site's language). The script maintains a `UI_LABELS` dictionary with pre-translated labels for common languages (en, fr, pt, es). For each language:
- Navigation: Home, About, Services, Gallery, Reviews, Hours, Contact
- Section headings: About Us, Our Services, Customer Reviews, Photo Gallery, Opening Hours, Contact Us
- Footer: Photos via Google

The `collect_translatable_strings()` function accepts a `default_lang` parameter and uses the correct labels from `UI_LABELS` for that language. For multi-language sites, translated versions also get overridden with the correct `UI_LABELS` for their language (not AI-translated from English).

Hours from Google Places (which arrive in English like "Monday: Closed") must also be translated to the target language — either via the `UI_LABELS` mechanism or as part of the AI translation batch.

If a language is not in `UI_LABELS`, the AI translation pass handles it.

### Translation

For each requested language beyond the source language of the scraped content:
- Use the Anthropic API.
- Ask the user which model to use; default to **Claude Haiku** if they press Enter.
- Prompt the user for the `ANTHROPIC_API_KEY` on each run (do not assume one is cached) and write it to `.env`.
- Batch all strings into a single API call per language to minimize cost.
- Cache translations in `<project>/data/i18n/<lang>.json` and reuse on regeneration.

### Website Generation

Output a static site under `<project>/site/`:

- `index.html` (default language) + `<lang>/index.html` for each other language
- `assets/css/style.css` using the extracted palette via CSS variables
- `assets/images/` (already populated)
- A language switcher in the header
- Sections: hero (with best photo + business name + tagline), about (with CTA), services (with descriptions), **customer reviews** (star rating summary + individual review cards with author, stars, text, time — only shown if reviews exist), photo gallery, hours, contact (address, phone, email, map embed using lat/lng), footer with **SVG social media icons** (circular buttons for Facebook, Instagram, TikTok, YouTube, LinkedIn, X/Twitter, WhatsApp — only shown if link was found during scraping)
- Responsive, mobile-first, no JS framework — vanilla HTML + CSS + minimal JS for the gallery lightbox and language switcher
- Proper `<html lang="...">`, `hreflang` alternate links, Open Graph tags, JSON-LD `LocalBusiness` schema
- Include a "Photos via Google" attribution in the footer (Google Places ToS requirement) — only if Google data was used

### Project Structure

```
<PROJECTS_ROOT>/<subdomain>/
├── data/
│   ├── business.json
│   ├── ai_copy.json
│   ├── palette.json
│   └── i18n/{en,fr,pt,...}.json
├── assets/
│   └── images/
│       ├── mimic/           # reference screenshot
│       ├── logo.svg         # fetched or generated logo
│       └── photo-01.jpg ...
└── site/
    ├── index.html
    ├── fr/index.html
    └── assets/css/style.css
```

### Requirements

- Use `rich` for CLI prompts and progress bars
- Use `python-dotenv` for API keys and `PROJECTS_ROOT`
- Use `jinja2` for HTML templates (store templates in `./templates/`)
- Use `pathlib.Path` for all path handling (cross-platform; handles Windows spaces correctly)
- Add a `requirements.txt`
- Add a `--dry-run` flag that does scraping but skips site generation
- Add a `--regenerate` flag that skips scraping and rebuilds from cached `business.json`
- Print a final summary with the folder path and a `python -m http.server` command pointing at the output

### SEO (mandatory)

After site generation, ALWAYS run these two skills in order:

1. **`/seo-prebuild`** — set up SEO infrastructure: sitemap.xml, robots.txt, canonical URLs, JSON-LD templates, OG image generation, and breadcrumbs. Run this on the generated `site/` directory.
2. **`/seo-audit`** — audit the generated site for SEO issues: validate structured data (JSON-LD `LocalBusiness` schema), check OG tags, meta tags, hreflang, missing fields (location, startDate, description, image), and fix any findings.

These steps are NOT optional. Every site generated by Site Forge must pass both SEO checks before being considered complete.

---

Start by laying out the file structure and `requirements.txt`, then implement step by step. Confirm each major module with me before moving to the next.

---

## Example `.env`

```
PROJECTS_ROOT=C:\Users\denin\Documents\01 - Destino Final - Folders\01 - AI Projects\09 - website-developer
GOOGLE_PLACES_API_KEY=
ANTHROPIC_API_KEY=
```

## Notes for future tweaking

- **Google Places ToS**: caching duration is limited and photo attribution is required. Footer credit handles the latter.
- **Palette extraction**: `colorthief` gives cleaner brand-identity results than raw k-means on pixels. Swap if needed.
- **Copy generation**: optional second pass where Claude writes hero tagline + "about" copy from scraped data instead of stitching raw strings — produces less templated output.
- **Stack swap**: replace Jinja2 + vanilla HTML with Astro or Eleventy if you want a JS-based build with components.
- **Compliance hooks**: if used commercially, add PIPEDA/LGPD/Law 25 footer (privacy notice, contact for data requests) since you're aggregating business data.
- **Multi-business mode**: extend to accept a CSV of businesses and batch-generate sites.
