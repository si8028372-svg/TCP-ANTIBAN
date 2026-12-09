TCP BOT — UI UPDATE
===================

Changes in this package:
- Replaced GLORY branding/artwork with TCP BOT.
- Removed file-delete and folder-delete controls from the dashboard.
- Removed default-file removal and account-delete controls from the admin UI.
- Kept the existing responsive stylesheet and blue/cyan visual theme.

Install:
1. Back up your current templates/ and static/ folders.
2. Copy this package's templates/*.html into your Flask project's templates/ folder.
3. Copy static/style.css into your Flask project's static/ folder.
4. Restart Flask and hard-refresh the browser.

IMPORTANT SECURITY NOTE:
This ZIP contains templates and CSS only; it does NOT contain app.py. The delete buttons are removed from the UI, but any existing backend delete routes may still work if called directly. To disable deletion completely, provide app.py so those routes can be removed or return HTTP 403.
