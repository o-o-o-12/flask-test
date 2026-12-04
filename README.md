# Safeguard Audit

**ITEC 4750 Senior Capstone – Team 5**  
*Team Members: Angela Bishop, Truitt Cousin, Jonathan Dawson, Catherine Feddon, Viviana Medina-Gonzalez*

## Overview
Safeguard Audit is a local-first, open-source cybersecurity preliminary self-assessment tool built for small businesses without dedicated IT staff. It guides users through a five-step workflow (**Start → Scan → Questions → Results → Report**) mapped to 12 foundational **NIST SP 800-171** controls, combining 5 read-only Windows PowerShell host checks with 7 plain-English organizational questions.

*Disclaimer: Safeguard Audit provides a preliminary assessment to guide internal remediation and is not a formal compliance certification.*

## Tech Stack
* **Backend:** Python 3.9+ / Flask 3.1.3 (localhost `127.0.0.1`)
* **Database:** MySQL
* **Frontend:** HTML5, CSS, JavaScript
* **Automated Host Checks:** Read-only Windows PowerShell 5.1 (`-NoProfile`, non-interactive)

## Repository Structure
* `/dist/app.exe` – Standalone Windows launcher for starting Safeguard Audit locally
* `/database` – MySQL schema and database setup files
* `VM_SETUP.md` – Step-by-step local environment and MySQL configuration guide

## Quick Start (Windows)
1. Download or clone this repository.
2. Configure the local MySQL database using the instructions in `VM_SETUP.md`.
3. Launch the application using `/dist/app.exe` (or start the Flask server locally via Python).
4. Open the local URL in any modern web browser to begin the five-step assessment.
