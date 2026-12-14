# Gather & RSVP

A mobile-friendly RSVP web app built with Flask and SQLite.

## Features
- Organizer login and event dashboard
- Create reusable events with date, time, location, and message
- Shareable guest invitation page
- Guest-entered name, Yes / No / Maybe, party size, and optional note
- Guest can submit again using the same name to update their response
- Organizer headcount and response list
- Copy invitation link or open a prefilled SMS draft on a phone

## Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Set an organizer password and secret key before running:

**PowerShell**
```powershell
$env:ADMIN_PASSWORD="choose-a-strong-password"
$env:SECRET_KEY="replace-with-a-long-random-secret"
python app.py
```

**macOS/Linux**
```bash
export ADMIN_PASSWORD="choose-a-strong-password"
export SECRET_KEY="replace-with-a-long-random-secret"
python app.py
```

Open http://127.0.0.1:5000

Default local event is not pre-created; create it from the dashboard. The event form is prefilled with the Sunday Fellowship Dinner details (December 13, 2026, 2:00 PM, Mamaw's House).

## Deploy to Render

1. Push this folder to a GitHub repository.
2. In Render, choose **New + → Blueprint** and select the repository.
3. Set `ADMIN_PASSWORD` to a strong, unique password in the Render environment settings.
4. Deploy. Render's persistent disk keeps the SQLite database between deploys.

## SMS behavior

The **Open text message** link opens the phone's messaging app with invitation text and the RSVP URL prefilled. The organizer chooses recipients and sends the message. This starter app does not send bulk SMS automatically. Automated SMS and reminder delivery can be added later using a provider such as Twilio, with appropriate consent and opt-out handling.

## Production notes

- Change `ADMIN_PASSWORD` and `SECRET_KEY`; never use the development defaults in production.
- The starter organizer login is a single shared password. Add individual organizer accounts if multiple hosts need access.
- Use HTTPS (Render provides it).
- The current SQLite deployment assumes a single app instance and a persistent disk.
