---
name: site-forge
description: Generate multilingual static information websites for local businesses by scraping Google Places and public data, extracting a color palette from a reference screenshot, and producing a deployable static site. Use this skill whenever the user wants to build, generate, scaffold, or create a website for a local business, restaurant, shop, or service provider — especially when they mention pulling data from Google Maps, mimicking a reference site's visual identity, supporting multiple languages, or scaffolding a project under a specific domain/subdomain. Trigger even when the user says things like "make a site for [business]", "scrape this business and build a landing page", "create a website project", or "spin up a multilingual site".
---

# Site Forge

Builds a Python CLI (`site_forge.py`) that interactively scaffolds a multilingual static website for a local business. The skill drives Claude Code to produce the full project: data scraping (Google Places + business website), image download, color-palette extraction from a reference screenshot, AI-translated copy, and a responsive static site with language routing.

## When to use this skill

Trigger when the user wants to:
- Generate a website for a real-world business using public data
- Scrape Google Maps / Google Places listings into a site
- Build a multilingual static site (EN/FR/PT/ES, etc.)
- Mimic an existing site's visual identity from a screenshot
- Scaffold a new website project under a configured `PROJECTS_ROOT`

## How to use this skill

1. **Read the master prompt** at `references/site_forge_prompt.md`. It contains the complete spec Claude Code should follow.
2. **Confirm key parameters with the user before pasting the prompt:**
   - Has `PROJECTS_ROOT` been set in `.env` yet? (Default Windows path is in the prompt.)
   - Domain + subdomain for this project
   - Business name + location
   - Languages (ISO codes, comma-separated; first is default)
   - Color identity: either a path to a reference screenshot, OR a mood/feeling description (e.g. "love, calm, tenderness"), OR skip for defaults
   - Whether to use Google Places API (key required) or enter business data manually
   - Anthropic model for translation (default: Haiku)
3. **Hand the prompt to Claude Code** — copy the PROMPT section of the reference file into Claude Code. The script is built interactively, module by module, with confirmations at each step.
4. **MANDATORY: Run SEO skills after site generation:**
   - Run `/seo-prebuild` on the generated `site/` directory to set up sitemap, robots.txt, canonical URLs, OG images, and breadcrumbs
   - Run `/seo-audit` to validate structured data, OG tags, meta tags, hreflang, and fix any findings
   - **These two steps are NOT optional** — every Site Forge project must pass both before being considered complete
5. **Defaults to remember:**
   - All code, comments, and CLI prompts in **English** regardless of the website's content languages
   - Cost minimization is a global rule: batch API calls, cache aggressively, never re-fetch
   - `pathlib.Path` for all path handling (Windows spaces matter)
   - Translation default model = Claude Haiku unless user picks otherwise

## Project output structure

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
│       └── photo-01.jpg ...
└── site/
    ├── index.html
    ├── fr/index.html
    └── assets/css/style.css
```

## Customization hooks

The reference prompt has a "Notes for future tweaking" section covering:
- Swapping `colorthief` for a different palette extractor
- Adding an LLM copy-generation pass for hero/about text
- Swapping Jinja2 + vanilla HTML for Astro or Eleventy
- Adding PIPEDA / LGPD / Quebec Law 25 compliance footers
- Multi-business batch mode via CSV input

If the user asks for any of these, edit the master prompt at `references/site_forge_prompt.md` before handing it to Claude Code.

## Files

- `references/site_forge_prompt.md` — the full master prompt (current version: v6). This is the artifact handed to Claude Code.
