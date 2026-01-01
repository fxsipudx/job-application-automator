# Job Application Automation Tool

Automate your job application process with AI-powered resume tailoring and cover letter generation. This tool reads job descriptions from a Google Sheet, uses Gemini AI to create tailored resumes and cover letters, formats them as professional Google Docs, and updates your tracking sheet with links.

## Features

- **AI-Powered Customization**: Uses Google's Gemini AI to tailor your resume and generate compelling cover letters for each job
- **Batch Processing**: Process multiple job applications in one run
- **Professional Formatting**: Creates well-formatted Google Docs with proper styling
- **Automatic Organization**: Moves generated documents to a specified Google Drive folder
- **Progress Tracking**: Updates your Google Sheet with document links and status
- **Smart Skipping**: Automatically skips already-processed rows

## How It Works

```
Google Sheet (Job Descriptions)
         ↓
    Gemini AI (Tailoring)
         ↓
   Google Docs (Formatted Resume + Cover Letter)
         ↓
   Google Drive (Organized in folder)
         ↓
   Google Sheet (Updated with links)
```

## Prerequisites

- Python 3.8+
- Google Cloud Project with enabled APIs
- Gemini API key

## Setup

### 1. Clone the Repository

```bash
git clone <repository-url>
cd "Resume + Cover letter automater"
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Set Up Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (or select existing)
3. Enable the following APIs:
   - Google Sheets API
   - Google Docs API
   - Google Drive API
4. Create OAuth 2.0 credentials:
   - Go to **APIs & Services > Credentials**
   - Click **Create Credentials > OAuth client ID**
   - Select **Desktop application**
   - Download the JSON file
   - Rename it to `client_secret.json` and place in project root

### 4. Get Gemini API Key

1. Go to [Google AI Studio](https://makersuite.google.com/app/apikey)
2. Create an API key
3. Copy the key for the next step

### 5. Configure the Application

```bash
cp config.example.py config.py
```

Edit `config.py` and fill in your values:

| Setting | Description | Where to Find |
|---------|-------------|---------------|
| `RESUME_DOC_ID` | Your base resume document ID | URL: `docs.google.com/document/d/{ID}/edit` |
| `JOBS_SHEET_ID` | Job tracking spreadsheet ID | URL: `docs.google.com/spreadsheets/d/{ID}/edit` |
| `OUTPUT_FOLDER_ID` | Drive folder for generated docs | URL: `drive.google.com/drive/folders/{ID}` |
| `GEMINI_API_KEY` | Your Gemini API key | Google AI Studio |

### 6. Set Up Your Google Sheet

Create a Google Sheet with the following columns:

| Column A | Column B | Column C | Column D | Column E |
|----------|----------|----------|----------|----------|
| Job Description | Resume Link | Changes | Cover Letter Link | Status |

- **Row 1**: Headers (skipped by the tool)
- **Row 2+**: Paste job descriptions in Column A
- Leave columns B-E empty; they'll be filled automatically

## Usage

```bash
python main.py
```

On first run, a browser window will open for Google OAuth authentication. Grant the requested permissions.

### What Happens

1. Authenticates with Google APIs
2. Reads your base resume from Google Docs
3. Fetches unprocessed job descriptions from the sheet
4. For each job:
   - Extracts company name using AI
   - Generates a tailored resume
   - Generates a custom cover letter
   - Creates formatted Google Docs
   - Moves documents to your output folder
   - Updates the sheet with links and marks as "Done"

## Customization

### Cover Letter Style

Edit `COVER_LETTER_INSTRUCTIONS` in `config.py` to adjust the AI's writing style for cover letters.

### Resume Format

The resume is generated with:
- Times New Roman font
- Professional section headers with borders
- Bullet points for experience
- Centered contact information

## Project Structure

```
├── main.py              # Main application logic
├── config.py            # Your configuration (gitignored)
├── config.example.py    # Configuration template
├── requirements.txt     # Python dependencies
├── token.json           # OAuth tokens (auto-generated, gitignored)
└── client_secret.json   # Google OAuth credentials (gitignored)
```

## Troubleshooting

### "Rate limit hit" messages
The tool automatically handles rate limits with exponential backoff. If issues persist, increase `API_DELAY_SECONDS` in config.

### "No new jobs to process"
All rows in your sheet either have no job description or already have a status. Add new job descriptions or clear the Status column.

### Authentication errors
Delete `token.json` and run again to re-authenticate.

### Missing permissions
Ensure your Google Cloud project has all three APIs enabled (Sheets, Docs, Drive).

## Security Notes

- Never commit `config.py`, `token.json`, or `client_secret*.json`
- The `.gitignore` file is configured to exclude these automatically
- Keep your API keys secure and rotate them if exposed

## License

MIT License - feel free to modify and use for your job search!

---

*Built to make job applications less tedious and more personalized.*
