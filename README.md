# DigiSeva – Digital Government Service Portal

A Flask + SQLite academic demonstration project for online government-service applications and a multi-level review workflow.

## Features

### Citizen
- Register and log in
- Browse available services and submit applications
- Upload PDF/JPG/PNG supporting documents (10 MB maximum)
- Track application status and the activity timeline using the application ID
- Receive in-portal notifications
- Request an appointment and view appointment-request status, including RTO test/inspection visit requests
- Apply for RTO services with structured licence, vehicle, vehicle-class, preferred test date and RTO office fields
- Use the RTO challan lookup demonstration with clearly fictional sample records
- Use the basic English/Kannada/Hindi navigation language selector
- Download a clearly labelled demonstration approval certificate after approval

### Regular officer
- Separate officer login created by the administrator
- View applications in the initial-review queue
- Review uploaded documents and record document-check results
- Update initial review status and forward eligible applications to the government approval stage
- Add notes and create an activity-history record
- Cannot issue the final approval or rejection

### Government approval officer
- Separate role and dashboard, provisioned by the administrator
- Sees forwarded applications for the officer's assigned department
- Reviews supporting documents and records the final decision (Approved, Rejected, or Documents Required)
- Decision and note are added to the audit timeline and a citizen notification is created

### RTO module
- RTO services: learner's licence, driving licence, renewal, duplicate licence, new vehicle registration, duplicate RC, RC transfer/address change and fitness certificate request
- Dedicated RTO officer desk is configured by creating a regular officer with department exactly `RTO Department`
- Create a matching government approval officer with department exactly `RTO Department` for final decisions
- RTO application form captures relevant optional details and sends them through the same tracked multi-level workflow
- RTO application counts appear in administrator reports
- Sample challan lookup uses fictional records only; it is not a real challan service

### Administrator
- Create regular officers and government approval officers
- Add or disable services
- Publish announcements
- Review applications and basic analytics
- Review appointment requests and update their status

### Other project features
- Department-wise and status-wise application reports
- Public Grievance is included as a service category; citizens can submit a grievance and supporting evidence through the normal application form
- Database migration adds the new workflow tables/columns to an existing `digiseva.db` without intentionally deleting existing application/user data

## Setup on Windows / VS Code

Open the folder that directly contains `app.py` and `requirements.txt` in VS Code. In the VS Code PowerShell terminal:

```powershell
py -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser. Keep the terminal running while using the site.

If a virtual environment already exists, activate it rather than creating another one.

## Initial administrator account

- Email: `admin@digiseva.local`
- Password: `Admin@123`

Log in as admin and create the regular officer and government approval officer accounts. Set their department names to exactly match the department assigned to the service (for example, `Revenue Department` or `RTO Department`). For the RTO workflow, create both a regular officer and a government approval officer using the exact department name `RTO Department`.

## Demonstration workflow

1. Register a citizen and submit an application.
2. Log in as a regular officer and set the application to Under Review, check the uploaded document, then select Forwarded for Approval.
3. Log in as a government approval officer whose department matches the service department. Review the forwarded application and record a final decision.
4. Log back in as the citizen to view the notification and status. Public tracking also displays the application activity timeline.

## Important limitations and safety

- This is an academic demonstration, not an official government portal. It is not connected to government databases, Aadhaar, DigiLocker, official certificate systems, payment gateways, or SMS/email services.
- Appointment requests, including RTO driving-test/inspection requests, are demonstration requests only. The admin can update their in-portal status; no real appointment is booked with a government office.
- RTO challan lookup displays fictional sample data only. Real vehicle, licence, registration, test-slot and challan information requires authorised integration with the relevant transport department / Parivahan services.
- The English/Kannada/Hindi selector currently translates common navigation labels only; it is not a full translation of every page.
- The approval PDF is not a legally valid government certificate.
- The default administrator credentials and development secret key must be changed before any deployment. Use HTTPS, a strong environment-based `SECRET_KEY`, secure file validation/storage, CSRF protection, rate limiting, backups, and a security review before exposing the application publicly.
