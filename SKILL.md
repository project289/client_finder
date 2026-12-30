---
name: proxmox-client-finder
description: Find qualified freelance clients for Proxmox server setup ($100–$300+ budget, Payoneer-friendly) in USA, UK, Canada, and Pakistan using the proxmox-lead-finder MCP scraper across 10 free search engines.
---

# Proxmox Client Finder Skill

## Ideal Client Profile (ICP)
- **Service needed:** Proxmox VE installation, cluster/HA setup, VMware/ESXi migration, ZFS/Ceph storage, Proxmox Backup Server (PBS), VLAN/OPNsense/pfSense networking, or homelab/SMB server consolidation.
- **Budget:** $100–$300+ USD (or equivalent: ~£80–£240+, ~C$140–C$420+, ~PKR 28,000–85,000+).
- **Countries:** USA, UK, Canada, Pakistan.
- **Payment:** Payoneer preferred. In `smart` mode, accept remote/invoice-friendly leads and clearly mark whether Payoneer is `explicit_payoneer` vs `unknown_confirm_payoneer`.

## Mandatory Workflow
1. Always call `build_proxmox_queries` first (or craft targeted boolean queries covering both direct buying intent and SMBs/agencies likely to need Proxmox setup).
2. Run `search_10_engines` on 4–6 varied queries. Report which of the 10 engines succeeded or got rate-limited.
3. **Discard noise before scraping:** Skip official docs (`pve.proxmox.com`), tutorials, YouTube videos, Wikipedia, generic news, and **competitors** (other sysadmins/MSPs selling Proxmox services rather than buying them).
4. Call `scrape_leads` on up to 25 promising URLs to pull real emails, contact links, budget hints, country matches, and Payoneer indicators.
5. Verify each returned lead actually looks like a *buyer* or *business contact* (not a scraper artifact). Never invent or guess an email address—only output emails returned by the tool.
6. Call `save_leads_csv` to save all qualified leads to `~/Desktop/proxmox_leads.csv` (deduplicated).
7. Return:
   - A short summary of engines queried & leads found with verified emails.
   - A ranked table: `Score | Client / Title | Country | Budget | Payoneer Status | Email(s) | Link | Need Summary`.
   - Short, non-spammy cold outreach drafts for the top 3 leads that naturally ask if they're comfortable paying via **Payoneer** (USD invoice).

## Compliance Reminder
Only collect publicly listed business/post contact details and remind the user to personalize outreach and comply with applicable email laws (e.g., CAN-SPAM, UK GDPR/PECR, CASL).