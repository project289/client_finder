# client_finder
# Proxmox Client Finder Agent (Claude Desktop MCP + Skill)

A local **MCP scraper server + Claude Skill** for the **Claude Desktop (Electron) app** (not Claude Code) that finds prospective clients for **Proxmox server setup** ($100–$300+ budget, Payoneer-friendly) across **USA, UK, Canada, and Pakistan**.

## Features
- Searches **10 free search engines** (no API keys required):
  `google`, `bing`, `brave`, `duckduckgo`, `yahoo`, `yandex`, `mojeek`, `startpage`, `ecosia`, `searxng`
- Visits candidate pages (and follows contact/about pages automatically)
- Extracts emails (including `mailto:`, obfuscated `[at]`/`[dot]`, and Cloudflare `data-cfemail`), phones, social links, budget hints, country signals, and Payoneer signals
- Scores leads (0–100) and saves deduplicated results to `~/Desktop/proxmox_leads.csv`
- Includes `SKILL.md` playbook + one-click MCP prompt (`find_proxmox_clients`)

## Quick Setup

### 1. Install dependencies
Requires **Python 3.10+**.

**Windows (PowerShell):**
```powershell
cd C:\proxmox-lead-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
