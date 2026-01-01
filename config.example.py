"""
Configuration for Job Application Automation Tool

SETUP INSTRUCTIONS:
1. Copy this file and rename it to config.py
2. Fill in your values below
3. Never commit config.py to version control
"""

# =============================================================================
# GOOGLE IDS
# =============================================================================

# Your base resume Google Doc ID
# Find it in the URL: https://docs.google.com/document/d/YOUR_DOC_ID/edit
RESUME_DOC_ID = "your-resume-doc-id-here"

# Google Sheet ID containing job descriptions
# Find it in the URL: https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit
JOBS_SHEET_ID = "your-sheet-id-here"

# Google Drive folder ID where generated resumes/cover letters will be saved
# Find it in the URL: https://drive.google.com/drive/folders/YOUR_FOLDER_ID
OUTPUT_FOLDER_ID = "your-folder-id-here"

# Google OAuth credentials file (downloaded from Google Cloud Console)
CREDENTIALS_FILE = "client_secret.json"

# =============================================================================
# API KEYS
# =============================================================================

# Gemini API Key
# Get it from: https://makersuite.google.com/app/apikey
GEMINI_API_KEY = "your-gemini-api-key-here"

# =============================================================================
# SHEET CONFIGURATION
# =============================================================================

# Name of the sheet tab (the tab at BOTTOM of spreadsheet, not the file name)
SHEET_NAME = "Sheet1"

# =============================================================================
# COVER LETTER STYLE
# =============================================================================

COVER_LETTER_INSTRUCTIONS = """
STORYTELLING APPROACH:
- Write like a human, not a robot. This is a person with dreams, struggles, and a unique journey.
- Find the "origin story" - what moment or experience sparked their passion for this field?
- Highlight a challenge they overcame and what it taught them - vulnerability builds connection.
- Use sensory details and specific moments rather than vague claims.
- Show the candidate's values through actions, not just words.

EMOTIONAL RESONANCE:
- Make the hiring manager curious to learn more about this person.
- Create a sense of destiny - like this candidate and this role were meant to find each other.
- Balance professionalism with warmth and authenticity.
- Let their personality shine through - quirks and passion are memorable.

STRUCTURE:
- Hook them in the first sentence - no generic openings.
- Build a narrative arc: past experience -> present capabilities -> future contribution.
- End with confident enthusiasm, not desperate pleading.
- Keep it concise but impactful - every word should earn its place.
"""

# =============================================================================
# API SETTINGS (usually no need to change)
# =============================================================================

MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 5
API_DELAY_SECONDS = 2
