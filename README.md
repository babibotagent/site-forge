# Site Forge

Python CLI that generates multilingual static websites for local businesses using Google Places data, AI-generated copy, and responsive design.

## Features

- Scrapes business data from **Google Places API** (name, address, hours, photos, reviews)
- Generates **AI-written copy** using Claude (services, about text, taglines)
- **Full localization** — UI labels, hours, reviews translated to target language(s)
- AI-generated **color palette** from mood description
- **Logo** fetched from business website or auto-generated as SVG
- **SVG service illustrations** auto-generated when fewer than 5 photos available
- **Social media icons** (Facebook, Instagram, TikTok, YouTube, LinkedIn, X, WhatsApp)
- Responsive static HTML + CSS with lightbox gallery, JSON-LD schema, hreflang tags
- `--config` mode for non-interactive batch runs
- `--dry-run` and `--regenerate` flags
- **API keys wiped from `.env` after each run** (security-first)

## Supported Languages

English (en), French (fr), Portuguese (pt), Spanish (es)

## Quick Setup

### 1. Clone and install

```bash
git clone https://github.com/babibotagent/site-forge.git
cd site-forge
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and set `PROJECTS_ROOT` to the folder where generated sites will be saved.

### 3. Get API keys

- **Google Places API Key**: [Google Cloud Console](https://console.cloud.google.com/) — enable Places API
- **Anthropic API Key**: [Anthropic Console](https://console.anthropic.com/)

Keys are entered at runtime and wiped from `.env` after each run.

## Usage

### Interactive mode

```bash
python site_forge.py
```

Follow the prompts to enter business name, domain, languages, mood, etc.

### Config mode (recommended)

Create a JSON config file:

```json
{
  "domain": "my-business.example.com",
  "subdomain": "my-business",
  "business_query": "My Business Name, City, Province",
  "languages": "en,fr",
  "use_google": true,
  "mood_description": "Modern clean professional. Blue tones, trustworthy."
}
```

Run:

```bash
python site_forge.py --config run_config.json
```

### Other flags

```bash
python site_forge.py --config config.json --dry-run       # Fetch data only, skip site generation
python site_forge.py --config config.json --regenerate    # Rebuild from cached data
```

## Output Structure

```
<PROJECTS_ROOT>/<subdomain>/
├── data/
│   ├── business.json       # Raw scraped data
│   ├── ai_copy.json        # AI-generated services/copy
│   ├── palette.json        # Color palette
│   └── i18n/
│       ├── en.json          # English strings
│       └── fr.json          # French strings
├── assets/
│   └── images/
│       ├── images.json      # Image manifest
│       ├── logo.svg         # Logo (downloaded or generated)
│       ├── photo-01.jpg ... # Google Places photos
│       └── photo-service-*.svg  # Generated illustrations
└── site/
    ├── index.html           # Main language
    ├── fr/index.html        # Secondary language(s)
    └── assets/
        ├── css/style.css
        └── images/          # Copied for deployment
```

## Using with Claude Code

This repo includes a Claude Code skill at `.claude/skills/site-forge/`. To use it:

1. Copy the `.claude/` folder to your Claude Code skills directory (`~/.claude/skills/` or project-level)
2. In Claude Code, type: "create a website for [business name]"
3. The skill will guide the process automatically

## Deploy to GitHub Pages

After generating a site:

```bash
cd <PROJECTS_ROOT>/<subdomain>/site
git init && git add -A && git commit -m "Initial commit"
gh repo create your-username/your-site --public --source=. --push
gh api -X POST "repos/your-username/your-site/pages" -f "source[branch]=master" -f "source[path]=/"
```

Your site will be live at `https://your-username.github.io/your-site/`

## License

MIT
