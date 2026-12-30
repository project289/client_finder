# Proxmox Client Finder Agent (MCP + Skill)

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Claude Desktop](https://img.shields.io/badge/Claude%20Desktop-Electron-D97757?style=for-the-badge&logo=anthropic&logoColor=white)
![Claude Code](https://img.shields.io/badge/Claude%20Code-MCP%20Compatible-DA7857?style=for-the-badge&logo=anthropic&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-10%20Free%20Engines-0EA5E9?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge)

A local **MCP scraper server + Claude Skill** built primarily for the **Claude Desktop (Electron) app** (and MCP-compatible with **Claude Code**) that finds prospective clients for **Proxmox server setup** ($100–$300+ budget, Payoneer-friendly) across **USA, UK, Canada, and Pakistan**.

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
