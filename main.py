"""
Job Application Automation Tool
Reads job descriptions from Google Sheets, generates tailored resumes and cover letters
using Gemini API, creates formatted Google Docs, and updates the sheet with links.
"""

import json
import re
import time
from pathlib import Path
from typing import Optional, Dict

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
import google.generativeai as genai

import config

# Google API Scopes
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/documents',
    'https://www.googleapis.com/auth/drive.file'
]

# Sheet range (derived from config) - quotes needed for names with spaces
# Columns: A=Job Description, B=Resume Link, C=Changes, D=Cover Letter Link, E=Status
DATA_RANGE = f"'{config.SHEET_NAME}'!A2:E"


# =============================================================================
# GOOGLE API AUTHENTICATION
# =============================================================================

def get_google_credentials():
    """
    Handles Google OAuth2 authentication.
    Creates token.json to store access tokens for future runs.
    """
    creds = None
    token_path = Path("token.json")
    credentials_path = Path(config.CREDENTIALS_FILE)

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not credentials_path.exists():
                raise FileNotFoundError(
                    f"{config.CREDENTIALS_FILE} not found. Download it from Google Cloud Console."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
            creds = flow.run_local_server(port=0)

        with open(token_path, 'w') as token:
            token.write(creds.to_json())

    return creds


def build_google_services(creds):
    """Build and return Google API service objects."""
    sheets_service = build('sheets', 'v4', credentials=creds)
    docs_service = build('docs', 'v1', credentials=creds)
    drive_service = build('drive', 'v3', credentials=creds)
    return sheets_service, docs_service, drive_service


# =============================================================================
# GOOGLE SHEETS FUNCTIONS
# =============================================================================

def read_sheet_data(sheets_service):
    """Read job descriptions and links from Google Sheet."""
    result = sheets_service.spreadsheets().values().get(
        spreadsheetId=config.JOBS_SHEET_ID,
        range=DATA_RANGE
    ).execute()

    rows = result.get('values', [])
    data = []

    for idx, row in enumerate(rows):
        if not row or not row[0].strip():
            continue

        # Check Status column (E, index 4) - skip if "Done" or any non-empty value
        status = row[4].strip().lower() if len(row) > 4 else ""
        if status:
            print(f"Row {idx + 2}: Status is '{row[4]}', skipping...")
            continue

        data.append({
            'row_number': idx + 2,
            'job_description': row[0] if len(row) > 0 else "",
        })

    return data


def update_sheet_row(sheets_service, row_number, resume_link, changes_explanation, cover_letter_link):
    """Update a specific row with generated links, changelog, and status."""
    range_name = f"'{config.SHEET_NAME}'!B{row_number}:E{row_number}"
    values = [[resume_link, changes_explanation, cover_letter_link, "Done"]]

    print(f"Row {row_number}: Updating sheet range {range_name}")
    print(f"Row {row_number}: Resume link: {resume_link}")
    print(f"Row {row_number}: Cover letter link: {cover_letter_link}")

    try:
        result = sheets_service.spreadsheets().values().update(
            spreadsheetId=config.JOBS_SHEET_ID,
            range=range_name,
            valueInputOption='USER_ENTERED',
            body={'values': values}
        ).execute()

        updated_cells = result.get('updatedCells', 0)
        print(f"Row {row_number}: Sheet updated successfully ({updated_cells} cells)")

        if updated_cells == 0:
            print(f"Row {row_number}: WARNING - No cells were updated!")

    except Exception as e:
        print(f"Row {row_number}: ERROR updating sheet - {str(e)}")
        raise


# =============================================================================
# GOOGLE DOCS FUNCTIONS
# =============================================================================

def read_google_doc(docs_service, doc_id):
    """Read content from a Google Doc and return as plain text."""
    document = docs_service.documents().get(documentId=doc_id).execute()

    content = []
    for element in document.get('body', {}).get('content', []):
        if 'paragraph' in element:
            for para_element in element['paragraph'].get('elements', []):
                if 'textRun' in para_element:
                    content.append(para_element['textRun'].get('content', ''))

    return ''.join(content)


def move_doc_to_folder(drive_service, doc_id, folder_id):
    """Move a Google Doc to a specific folder and make it shareable."""
    # Get current parents
    file = drive_service.files().get(fileId=doc_id, fields='parents').execute()
    previous_parents = ",".join(file.get('parents', []))

    # Move to target folder
    drive_service.files().update(
        fileId=doc_id,
        addParents=folder_id,
        removeParents=previous_parents,
        fields='id, parents'
    ).execute()

    # Make shareable
    drive_service.permissions().create(
        fileId=doc_id,
        body={'type': 'anyone', 'role': 'reader'}
    ).execute()

    return f"https://docs.google.com/document/d/{doc_id}/edit"


# =============================================================================
# GEMINI API FUNCTIONS
# =============================================================================

def setup_gemini():
    """Configure Gemini API."""
    genai.configure(api_key=config.GEMINI_API_KEY)
    return genai.GenerativeModel('gemini-2.0-flash-exp')


def call_gemini_with_retry(model, prompt: str, operation_name: str) -> Optional[str]:
    """Call Gemini API with retry logic for rate limiting."""
    for attempt in range(config.MAX_RETRIES):
        try:
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            error_msg = str(e).lower()
            if "quota" in error_msg or "rate" in error_msg:
                if attempt < config.MAX_RETRIES - 1:
                    wait_time = config.RETRY_DELAY_SECONDS * (2 ** attempt)
                    print(f"[!] Rate limit hit during {operation_name}. Waiting {wait_time}s...")
                    time.sleep(wait_time)
                    continue
            print(f"[!] Error during {operation_name}: {e}")
            return None
    return None


def extract_json_from_response(text: str) -> Optional[Dict]:
    """Extract JSON from response that might have markdown or extra text."""
    if not text:
        return None

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try markdown code blocks
    json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try to find JSON object
    json_match = re.search(r'\{.*\}', text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(0))
        except json.JSONDecodeError:
            pass

    return None


def extract_company_name(model, job_description: str) -> str:
    """Extract company name from job description using Gemini."""
    prompt = f"""Extract ONLY the company name from this job description.
Return just the company name, nothing else.
If you cannot find the company name, return "Company".

Job Description:
{job_description}"""

    response = call_gemini_with_retry(model, prompt, "company extraction")
    if not response:
        return "Company"

    company_name = response.strip()
    company_name = re.sub(r'[^\w\s-]', '', company_name)
    company_name = company_name.replace(' ', '_')

    return company_name if company_name else "Company"


def generate_tailored_resume(model, base_resume: str, job_description: str) -> Optional[Dict]:
    """Generate a tailored resume as structured JSON data."""
    prompt = f"""## Job Description
{job_description}

## My Current Resume
{base_resume}

## Instructions
1. Tailor my resume to match this job description using keywords from the job posting
2. Use strong action verbs and quantify achievements with metrics where possible
3. Keep it concise (1 page preferred)
4. Emphasize relevant skills and experience that match the job requirements
5. Do NOT fabricate experience or skills - only reorder/rephrase existing content

## Output Format
Return ONLY valid JSON with NO markdown, NO code blocks, NO extra text. Use this exact structure:

{{
  "name": "Full Name",
  "phone": "+1-234-567-8900",
  "email": "email@example.com",
  "linkedin": "linkedin.com/in/profile",
  "location": "City, Country",
  "summary": "Tailored 2-3 sentence professional summary emphasizing relevant experience and skills for this specific job",
  "experience": [
    {{
      "title": "Job Title",
      "company": "Company Name",
      "location": "City, Country",
      "dates": "Month Year - Month Year",
      "bullets": [
        "Achievement with quantified results and keywords from job posting",
        "Technical contribution highlighting relevant tools/technologies",
        "Impact statement showing business value"
      ]
    }}
  ],
  "education": [
    {{
      "institution": "University Name",
      "degree": "Degree Name and Field",
      "location": "City, Country",
      "dates": "Month Year - Month Year"
    }}
  ],
  "skills": {{
    "Programming & Analysis": "Relevant languages and tools from job requirements",
    "Domain Expertise": "Specialized knowledge areas relevant to position",
    "Tools & Technologies": "Software and frameworks matching job description",
    "Project Management": "Methodologies and management skills"
  }},
  "changes_summary": "Brief bullet points explaining what was changed and why"
}}

CRITICAL:
- Return ONLY the JSON object, no other text
- Include exactly 3 experience entries (most relevant ones)
- Each experience should have exactly 3 bullet points
- Each bullet point should be 120-160 characters maximum
- START every bullet point with a strong ACTION VERB
- Skills should have exactly 4 categories
- Keep summary to exactly 2 sentences
- Tailor ALL content to match job requirements using keywords from the job description"""

    response = call_gemini_with_retry(model, prompt, "resume customization")
    if not response:
        return None

    resume_data = extract_json_from_response(response)
    if not resume_data:
        print("[!] Failed to parse resume JSON")
        return None

    return resume_data


def generate_cover_letter(model, base_resume: str, job_description: str, company_name: str) -> Optional[Dict]:
    """Generate a cover letter as structured JSON data."""
    prompt = f"""## Job Description
{job_description}

## Candidate's Resume
{base_resume}

## Company Name
{company_name}

## Your Mission
Write a PROFESSIONAL cover letter that is polished, articulate, and compelling. The tone should be confident and business-appropriate while remaining personable and genuine.

## Style Instructions
{config.COVER_LETTER_INSTRUCTIONS}

## Output Format
Return ONLY valid JSON with NO markdown, NO code blocks, NO extra text:

{{
  "greeting": "Dear Hiring Manager,",
  "opening": "A strong, professional opening that immediately establishes relevance. Reference the specific role and briefly highlight your most compelling qualification. Be direct and confident - not generic.",
  "body_1": "Detail your relevant experience and achievements. Use clear, professional language to explain HOW your background directly addresses the job requirements. Include specific examples and quantifiable results where possible. Show expertise without being overly technical.",
  "body_2": "Demonstrate your understanding of the company and explain why you're drawn to this opportunity. Connect your professional values and career goals to the organization's mission. Show genuine interest based on research, not flattery.",
  "closing": "A confident conclusion that reiterates your enthusiasm and value. Include a clear call to action expressing your interest in discussing the opportunity further.",
  "sign_off": "Sincerely,",
  "name": "Full Name"
}}

CRITICAL WRITING GUIDELINES:
- Use PROFESSIONAL, SOPHISTICATED vocabulary - but ensure it remains clear and accessible
- Avoid overly casual language, slang, or clichés
- Avoid overly complex jargon - write to be understood by any professional reader
- NEVER start with "I am writing to apply" - instead, lead with your value proposition
- Be CONCISE - every sentence should serve a purpose
- Use active voice and strong action verbs
- Demonstrate confidence without arrogance
- Show enthusiasm professionally - avoid excessive exclamation marks or superlatives
- Each paragraph should be 2-4 well-crafted sentences
- The overall tone: polished, articulate, genuine, and business-ready
- Return ONLY the JSON object"""

    response = call_gemini_with_retry(model, prompt, "cover letter generation")
    if not response:
        return None

    cover_letter_data = extract_json_from_response(response)
    if not cover_letter_data:
        print("[!] Failed to parse cover letter JSON")
        return None

    return cover_letter_data


# =============================================================================
# DOCUMENT CREATION WITH GOOGLE DOCS API
# =============================================================================

def create_resume_doc(docs_service, resume_data: Dict, company_name: str) -> Optional[str]:
    """Create a professionally formatted resume using Google Docs API - optimized for fewer API calls."""
    print(f"[*] Creating resume for {company_name}...")

    try:
        # Create a new Google Doc
        doc = docs_service.documents().create(body={'title': f'{company_name}_Resume'}).execute()
        doc_id = doc.get('documentId')

        # Build all content first, then format in batches
        content_parts = []
        formatting_info = []  # Store formatting to apply later

        pos = 1  # Starting position in document

        # Name
        name = resume_data['name']
        formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(name), 'bold': True, 'font_size': 22})
        formatting_info.append({'type': 'para', 'start': pos, 'end': pos + len(name) + 1, 'alignment': 'CENTER'})
        content_parts.append(name + "\n")
        pos += len(name) + 1

        # Contact
        contact = f"{resume_data['phone']} | {resume_data['email']} | {resume_data['linkedin']} | {resume_data['location']}"
        formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(contact), 'font_size': 10})
        formatting_info.append({'type': 'para', 'start': pos, 'end': pos + len(contact) + 1, 'alignment': 'CENTER', 'space_below': 3})
        content_parts.append(contact + "\n")
        pos += len(contact) + 1

        # Professional Summary header
        header = "PROFESSIONAL SUMMARY"
        formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(header), 'bold': True, 'small_caps': True, 'font_size': 10.5})
        formatting_info.append({'type': 'para', 'start': pos, 'end': pos + len(header) + 1, 'space_above': 10, 'space_below': 3, 'border_bottom': True})
        content_parts.append(header + "\n")
        pos += len(header) + 1

        # Summary text
        summary = resume_data['summary']
        formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(summary), 'font_size': 10})
        content_parts.append(summary + "\n")
        pos += len(summary) + 1

        # Experience header
        header = "EXPERIENCE"
        formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(header), 'bold': True, 'small_caps': True, 'font_size': 10.5})
        formatting_info.append({'type': 'para', 'start': pos, 'end': pos + len(header) + 1, 'space_above': 10, 'space_below': 3, 'border_bottom': True})
        content_parts.append(header + "\n")
        pos += len(header) + 1

        # Experience entries
        for exp in resume_data.get('experience', []):
            # Job title + dates on same line
            title = exp['title']
            dates = exp['dates']
            # Use enough spaces to push dates right (will look approximate but avoids tables)
            line = f"{title}    {dates}"
            formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(title), 'bold': True, 'font_size': 10})
            formatting_info.append({'type': 'text', 'start': pos + len(title), 'end': pos + len(line), 'font_size': 10})
            content_parts.append(line + "\n")
            pos += len(line) + 1

            # Company + location
            company = exp['company']
            location = exp['location']
            line = f"{company}    {location}"
            formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(company), 'italic': True, 'font_size': 10})
            formatting_info.append({'type': 'text', 'start': pos + len(company), 'end': pos + len(line), 'font_size': 10})
            content_parts.append(line + "\n")
            pos += len(line) + 1

            # Bullets
            for bullet in exp.get('bullets', []):
                formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(bullet), 'font_size': 10})
                formatting_info.append({'type': 'bullet', 'start': pos, 'end': pos + len(bullet) + 1})
                content_parts.append(bullet + "\n")
                pos += len(bullet) + 1

        # Education header
        header = "EDUCATION"
        formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(header), 'bold': True, 'small_caps': True, 'font_size': 10.5})
        formatting_info.append({'type': 'para', 'start': pos, 'end': pos + len(header) + 1, 'space_above': 10, 'space_below': 3, 'border_bottom': True})
        content_parts.append(header + "\n")
        pos += len(header) + 1

        # Education entries
        for edu in resume_data.get('education', []):
            # Institution + location
            inst = edu['institution']
            location = edu['location']
            line = f"{inst}    {location}"
            formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(inst), 'bold': True, 'font_size': 10})
            formatting_info.append({'type': 'text', 'start': pos + len(inst), 'end': pos + len(line), 'font_size': 10})
            content_parts.append(line + "\n")
            pos += len(line) + 1

            # Degree + dates
            degree = edu['degree']
            dates = edu['dates']
            line = f"{degree}    {dates}"
            formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(degree), 'italic': True, 'font_size': 10})
            formatting_info.append({'type': 'text', 'start': pos + len(degree), 'end': pos + len(line), 'font_size': 10})
            content_parts.append(line + "\n")
            pos += len(line) + 1

        # Technical Skills header
        header = "TECHNICAL SKILLS"
        formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(header), 'bold': True, 'small_caps': True, 'font_size': 10.5})
        formatting_info.append({'type': 'para', 'start': pos, 'end': pos + len(header) + 1, 'space_above': 10, 'space_below': 3, 'border_bottom': True})
        content_parts.append(header + "\n")
        pos += len(header) + 1

        # Skills
        for category, skills in resume_data.get('skills', {}).items():
            line = f"{category}: {skills}"
            formatting_info.append({'type': 'text', 'start': pos, 'end': pos + len(category) + 1, 'bold': True, 'font_size': 10})
            formatting_info.append({'type': 'text', 'start': pos + len(category) + 2, 'end': pos + len(line), 'font_size': 10})
            content_parts.append(line + "\n")
            pos += len(line) + 1

        # === BATCH 1: Set margins and insert all content ===
        full_content = ''.join(content_parts)
        requests = [
            {
                'updateDocumentStyle': {
                    'documentStyle': {
                        'marginTop': {'magnitude': 36, 'unit': 'PT'},
                        'marginBottom': {'magnitude': 36, 'unit': 'PT'},
                        'marginLeft': {'magnitude': 50, 'unit': 'PT'},
                        'marginRight': {'magnitude': 50, 'unit': 'PT'}
                    },
                    'fields': 'marginTop,marginBottom,marginLeft,marginRight'
                }
            },
            {
                'insertText': {'location': {'index': 1}, 'text': full_content}
            }
        ]
        docs_service.documents().batchUpdate(documentId=doc_id, body={'requests': requests}).execute()

        # === BATCH 2: Apply all text formatting ===
        format_requests = []

        # Default font for entire document
        format_requests.append({
            'updateTextStyle': {
                'range': {'startIndex': 1, 'endIndex': pos},
                'textStyle': {
                    'fontSize': {'magnitude': 10, 'unit': 'PT'},
                    'weightedFontFamily': {'fontFamily': 'Times New Roman'}
                },
                'fields': 'fontSize,weightedFontFamily'
            }
        })

        # Apply specific formatting
        for fmt in formatting_info:
            if fmt['type'] == 'text':
                style = {}
                fields = []
                if fmt.get('bold'):
                    style['bold'] = True
                    fields.append('bold')
                if fmt.get('italic'):
                    style['italic'] = True
                    fields.append('italic')
                if fmt.get('font_size'):
                    style['fontSize'] = {'magnitude': fmt['font_size'], 'unit': 'PT'}
                    fields.append('fontSize')
                if fmt.get('small_caps'):
                    style['smallCaps'] = True
                    fields.append('smallCaps')
                if fields:
                    format_requests.append({
                        'updateTextStyle': {
                            'range': {'startIndex': fmt['start'], 'endIndex': fmt['end']},
                            'textStyle': style,
                            'fields': ','.join(fields)
                        }
                    })

        docs_service.documents().batchUpdate(documentId=doc_id, body={'requests': format_requests}).execute()

        # === BATCH 3: Apply paragraph formatting ===
        para_requests = []
        for fmt in formatting_info:
            if fmt['type'] == 'para':
                style = {}
                fields = []
                if fmt.get('alignment'):
                    style['alignment'] = fmt['alignment']
                    fields.append('alignment')
                if fmt.get('space_above') is not None:
                    style['spaceAbove'] = {'magnitude': fmt['space_above'], 'unit': 'PT'}
                    fields.append('spaceAbove')
                if fmt.get('space_below') is not None:
                    style['spaceBelow'] = {'magnitude': fmt['space_below'], 'unit': 'PT'}
                    fields.append('spaceBelow')
                if fmt.get('border_bottom'):
                    style['borderBottom'] = {
                        'color': {'color': {'rgbColor': {'red': 0, 'green': 0, 'blue': 0}}},
                        'width': {'magnitude': 0.5, 'unit': 'PT'},
                        'padding': {'magnitude': 1, 'unit': 'PT'},
                        'dashStyle': 'SOLID'
                    }
                    fields.append('borderBottom')
                if fields:
                    para_requests.append({
                        'updateParagraphStyle': {
                            'range': {'startIndex': fmt['start'], 'endIndex': fmt['end']},
                            'paragraphStyle': style,
                            'fields': ','.join(fields)
                        }
                    })
            elif fmt['type'] == 'bullet':
                para_requests.append({
                    'createParagraphBullets': {
                        'range': {'startIndex': fmt['start'], 'endIndex': fmt['end']},
                        'bulletPreset': 'BULLET_DISC_CIRCLE_SQUARE'
                    }
                })

        docs_service.documents().batchUpdate(documentId=doc_id, body={'requests': para_requests}).execute()

        print(f"[+] Resume created: {doc_id}")
        return doc_id

    except Exception as e:
        print(f"[!] Error creating resume: {e}")
        import traceback
        traceback.print_exc()
        return None


def create_cover_letter_doc(docs_service, cover_letter_data: Dict, company_name: str) -> Optional[str]:
    """Create a professionally formatted cover letter using Google Docs API."""
    print(f"[*] Creating cover letter for {company_name}...")

    try:
        # Create a new Google Doc
        doc = docs_service.documents().create(body={'title': f'{company_name}_CoverLetter'}).execute()
        doc_id = doc.get('documentId')

        # Build content
        content = f"""{cover_letter_data.get('greeting', 'Dear Hiring Manager,')}

{cover_letter_data.get('opening', '')}

{cover_letter_data.get('body_1', '')}

{cover_letter_data.get('body_2', '')}

{cover_letter_data.get('closing', '')}

{cover_letter_data.get('sign_off', 'Sincerely,')}
{cover_letter_data.get('name', '')}
"""

        # Insert content
        docs_service.documents().batchUpdate(
            documentId=doc_id,
            body={'requests': [{'insertText': {'location': {'index': 1}, 'text': content}}]}
        ).execute()

        # Apply formatting
        doc_end = len(content) + 1
        formatting_requests = [
            # Page margins
            {
                'updateDocumentStyle': {
                    'documentStyle': {
                        'marginTop': {'magnitude': 72, 'unit': 'PT'},
                        'marginBottom': {'magnitude': 72, 'unit': 'PT'},
                        'marginLeft': {'magnitude': 72, 'unit': 'PT'},
                        'marginRight': {'magnitude': 72, 'unit': 'PT'}
                    },
                    'fields': 'marginTop,marginBottom,marginLeft,marginRight'
                }
            },
            # Font styling
            {
                'updateTextStyle': {
                    'range': {'startIndex': 1, 'endIndex': doc_end},
                    'textStyle': {
                        'fontSize': {'magnitude': 11, 'unit': 'PT'},
                        'weightedFontFamily': {'fontFamily': 'Times New Roman'}
                    },
                    'fields': 'fontSize,weightedFontFamily'
                }
            },
            # Line spacing
            {
                'updateParagraphStyle': {
                    'range': {'startIndex': 1, 'endIndex': doc_end},
                    'paragraphStyle': {
                        'lineSpacing': 115,
                        'spaceAbove': {'magnitude': 0, 'unit': 'PT'},
                        'spaceBelow': {'magnitude': 6, 'unit': 'PT'}
                    },
                    'fields': 'lineSpacing,spaceAbove,spaceBelow'
                }
            }
        ]

        docs_service.documents().batchUpdate(
            documentId=doc_id,
            body={'requests': formatting_requests}
        ).execute()

        print(f"[+] Cover letter created: {doc_id}")
        return doc_id

    except Exception as e:
        print(f"[!] Error creating cover letter: {e}")
        return None


# =============================================================================
# MAIN ORCHESTRATION
# =============================================================================

def process_job_application(job_data, base_resume, model, docs_service, drive_service, sheets_service):
    """Process a single job application."""
    job_description = job_data['job_description']
    row_number = job_data['row_number']

    print(f"\nRow {row_number}: Processing...")

    # Extract company name
    print(f"Row {row_number}: Extracting company name...")
    company_name = extract_company_name(model, job_description)
    print(f"Row {row_number}: Company: {company_name}")

    # Generate tailored resume
    print(f"Row {row_number}: Generating tailored resume...")
    resume_data = generate_tailored_resume(model, base_resume, job_description)
    if not resume_data:
        raise Exception("Failed to generate resume data")

    changes_explanation = resume_data.get('changes_summary', 'Resume tailored for job requirements.')
    # Convert to string if Gemini returned a list
    if isinstance(changes_explanation, list):
        changes_explanation = '; '.join(str(item) for item in changes_explanation)
    elif not isinstance(changes_explanation, str):
        changes_explanation = str(changes_explanation)

    # Generate cover letter
    print(f"Row {row_number}: Generating cover letter...")
    cover_letter_data = generate_cover_letter(model, base_resume, job_description, company_name)
    if not cover_letter_data:
        raise Exception("Failed to generate cover letter data")

    # Create Google Docs
    resume_doc_id = create_resume_doc(docs_service, resume_data, company_name)
    if not resume_doc_id:
        raise Exception("Failed to create resume document")

    cover_letter_doc_id = create_cover_letter_doc(docs_service, cover_letter_data, company_name)
    if not cover_letter_doc_id:
        raise Exception("Failed to create cover letter document")

    # Move to target folder and get links
    print(f"Row {row_number}: Moving documents to Drive folder...")
    resume_link = move_doc_to_folder(drive_service, resume_doc_id, config.OUTPUT_FOLDER_ID)
    cover_letter_link = move_doc_to_folder(drive_service, cover_letter_doc_id, config.OUTPUT_FOLDER_ID)

    # Update Google Sheet
    update_sheet_row(sheets_service, row_number, resume_link, changes_explanation, cover_letter_link)

    print(f"Row {row_number}: Complete!")
    time.sleep(config.API_DELAY_SECONDS)
    return True


def main():
    """Main entry point."""
    print("=" * 60)
    print("Job Application Automation Tool")
    print("=" * 60)

    # Validate configuration
    if not config.JOBS_SHEET_ID or not config.RESUME_DOC_ID or not config.OUTPUT_FOLDER_ID or not config.GEMINI_API_KEY:
        print("\nERROR: Please fill in all values in config.py:")
        print("  - RESUME_DOC_ID")
        print("  - JOBS_SHEET_ID")
        print("  - OUTPUT_FOLDER_ID")
        print("  - GEMINI_API_KEY")
        return

    try:
        # Authenticate with Google APIs
        print("\n[1/4] Authenticating with Google APIs...")
        creds = get_google_credentials()
        sheets_service, docs_service, drive_service = build_google_services(creds)
        print("Authentication successful!")

        # Setup Gemini
        print("\n[2/4] Setting up Gemini API...")
        model = setup_gemini()
        print("Gemini API ready!")

        # Read base resume
        print("\n[3/4] Reading base resume from Google Docs...")
        base_resume = read_google_doc(docs_service, config.RESUME_DOC_ID)
        print(f"Base resume loaded ({len(base_resume)} characters)")

        # Read job data from sheet
        print("\n[4/4] Reading job descriptions from Google Sheet...")
        job_data_list = read_sheet_data(sheets_service)
        print(f"Found {len(job_data_list)} unprocessed job(s)")

        if not job_data_list:
            print("\nNo new jobs to process. All rows either empty or already have resume links.")
            return

        # Process each job
        print("\n" + "=" * 60)
        print("Processing Jobs")
        print("=" * 60)

        success_count = 0
        for job_data in job_data_list:
            try:
                process_job_application(job_data, base_resume, model, docs_service, drive_service, sheets_service)
                success_count += 1
            except Exception as e:
                print(f"Row {job_data['row_number']}: ERROR - {str(e)}")
                continue

        # Summary
        print("\n" + "=" * 60)
        print("Summary")
        print("=" * 60)
        print(f"Successfully processed: {success_count}/{len(job_data_list)} jobs")
        print("Check your Google Sheet for the generated links!")

    except FileNotFoundError as e:
        print(f"\nERROR: {str(e)}")
    except Exception as e:
        print(f"\nERROR: {str(e)}")
        raise


if __name__ == "__main__":
    main()
