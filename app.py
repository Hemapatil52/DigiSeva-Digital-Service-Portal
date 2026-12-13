import os, sqlite3, uuid
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory, abort, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from io import BytesIO

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

DATA_DIR = os.environ.get("DIGISEVA_DATA_DIR")

if DATA_DIR:
    DB_PATH = os.path.join(DATA_DIR, "digiseva.db")
    UPLOAD_FOLDER = os.path.join(DATA_DIR, "uploads")
else:
    DB_PATH = os.path.join(BASE_DIR, "digiseva.db")
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

STATUSES = ["Submitted", "Under Review", "Documents Required", "Forwarded for Approval", "Approved", "Rejected"]

SERVICES = [
    ("Revenue Department", "Income Certificate", "Proof of income, identity proof and address proof."),
    ("Revenue Department", "Caste Certificate", "Identity proof, address proof and supporting community documents."),
    ("Revenue Department", "Residence Certificate", "Identity proof and residence proof."),
    ("Civil Registration", "Birth Certificate Request", "Hospital record or supporting birth details and parent identity proof."),
    ("Civil Registration", "Death Certificate Request", "Hospital/death report and applicant identity proof."),
    ("Education", "Scholarship Application", "Student ID, study certificate, marks card and income details."),
    ("Agriculture", "Farmer Registration", "Identity proof, land details and bank details."),
    ("Social Welfare", "Pension Application", "Identity proof, age/income documents and bank details."),
    ("Food and Civil Supplies", "Ration Card Service", "Family member details and address proof."),
    ("Local Government", "Water Connection Request", "Property/address proof and applicant identity proof."),
    ("Public Grievances", "Public Grievance", "Describe the issue and attach supporting evidence if available."),
    ("RTO Department", "Learner's Licence Application", "Age proof, address proof, photograph and required declarations."),
    ("RTO Department", "Driving Licence Application", "Learner's licence details, age/address proof and driving test details."),
    ("RTO Department", "Driving Licence Renewal", "Existing driving licence, address proof and required medical form where applicable."),
    ("RTO Department", "Duplicate Driving Licence", "Existing licence details and supporting declaration for lost/damaged licence."),
    ("RTO Department", "New Vehicle Registration", "Dealer invoice, insurance, address proof and vehicle details."),
    ("RTO Department", "Duplicate Registration Certificate (RC)", "Vehicle registration details and supporting declaration for lost/damaged RC."),
    ("RTO Department", "RC Transfer / Change of Address", "Existing RC, identity/address proof and transfer documents where applicable."),
    ("RTO Department", "Vehicle Fitness Certificate Request", "Vehicle registration details and inspection appointment request.")
]

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
      phone TEXT, password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'citizen',
      department TEXT, created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS services(
      id INTEGER PRIMARY KEY AUTOINCREMENT, department TEXT NOT NULL, name TEXT NOT NULL,
      requirements TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS applications(
      id INTEGER PRIMARY KEY AUTOINCREMENT, application_no TEXT UNIQUE NOT NULL,
      citizen_id INTEGER NOT NULL, service_id INTEGER NOT NULL, applicant_name TEXT NOT NULL,
      details TEXT NOT NULL, document_name TEXT, status TEXT NOT NULL DEFAULT 'Submitted',
      officer_note TEXT, assigned_officer INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
      FOREIGN KEY(citizen_id) REFERENCES users(id), FOREIGN KEY(service_id) REFERENCES services(id),
      FOREIGN KEY(assigned_officer) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS notifications(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, message TEXT NOT NULL,
      is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
      FOREIGN KEY(user_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS announcements(
      id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
      created_at TEXT NOT NULL, author_id INTEGER
    );
    CREATE TABLE IF NOT EXISTS audit_logs(
      id INTEGER PRIMARY KEY AUTOINCREMENT, application_id INTEGER NOT NULL,
      actor_id INTEGER, action TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL,
      FOREIGN KEY(application_id) REFERENCES applications(id),
      FOREIGN KEY(actor_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS document_checks(
      id INTEGER PRIMARY KEY AUTOINCREMENT, application_id INTEGER NOT NULL,
      document_label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending',
      note TEXT, checked_by INTEGER, updated_at TEXT NOT NULL,
      UNIQUE(application_id, document_label),
      FOREIGN KEY(application_id) REFERENCES applications(id),
      FOREIGN KEY(checked_by) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS appointments(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
      department TEXT NOT NULL, purpose TEXT NOT NULL, appointment_date TEXT NOT NULL,
      appointment_time TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Requested',
      created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS demo_challans(
      id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_number TEXT UNIQUE NOT NULL,
      challan_number TEXT NOT NULL, offence TEXT NOT NULL, amount REAL NOT NULL,
      status TEXT NOT NULL DEFAULT 'Unpaid', issued_on TEXT NOT NULL
    );
    """)
    # Safe schema migration for databases created by earlier versions.
    columns = {r['name'] for r in con.execute("PRAGMA table_info(applications)").fetchall()}
    if 'forwarded_at' not in columns:
        con.execute("ALTER TABLE applications ADD COLUMN forwarded_at TEXT")
    if 'final_decision_by' not in columns:
        con.execute("ALTER TABLE applications ADD COLUMN final_decision_by INTEGER")
    existing_services = {r['name'] for r in con.execute("SELECT name FROM services").fetchall()}
    for service in SERVICES:
        if service[1] not in existing_services:
            con.execute("INSERT INTO services(department,name,requirements) VALUES(?,?,?)", service)
    # Clearly fictional records for demonstrating the challan lookup interface.
    if con.execute("SELECT COUNT(*) FROM demo_challans").fetchone()[0] == 0:
        con.executemany("INSERT INTO demo_challans(vehicle_number,challan_number,offence,amount,status,issued_on) VALUES(?,?,?,?,?,?)", [
            ("KA-00-DEMO-001", "DEMO-CH-1001", "Helmet rule demonstration entry", 500, "Unpaid", "2026-11-15"),
            ("KA-00-DEMO-002", "DEMO-CH-1002", "Signal rule demonstration entry", 1000, "Paid", "2026-11-20")
        ])
    if not con.execute("SELECT id FROM users WHERE email=?", ("admin@digiseva.local",)).fetchone():
        con.execute("INSERT INTO users(name,email,phone,password,role,department,created_at) VALUES(?,?,?,?,?,?,?)",
                    ("Portal Administrator","admin@digiseva.local","9999999999",
                     generate_password_hash("Admin@123"),"admin","Administration",datetime.now().isoformat(timespec="seconds")))
    con.commit()
    con.close()

def current_user():
    if "user_id" not in session: return None
    con = db()
    user = con.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    con.close()
    return user

@app.context_processor
def inject_globals():
    lang = session.get('language', 'en')
    labels = {
      'en': {'home':'Home','services':'Services','track':'Track Application','dashboard':'Dashboard','login':'Login','register':'Register','logout':'Logout'},
      'kn': {'home':'ಮುಖಪುಟ','services':'ಸೇವೆಗಳು','track':'ಅರ್ಜಿಯ ಸ್ಥಿತಿ','dashboard':'ಡ್ಯಾಶ್‌ಬೋರ್ಡ್','login':'ಲಾಗಿನ್','register':'ನೋಂದಣಿ','logout':'ಲಾಗ್ ಔಟ್'},
      'hi': {'home':'होम','services':'सेवाएँ','track':'आवेदन ट्रैक करें','dashboard':'डैशबोर्ड','login':'लॉगिन','register':'पंजीकरण','logout':'लॉग आउट'}
    }
    return {"current_user": current_user(), "year": datetime.now().year, "today": datetime.now().strftime('%Y-%m-%d'), "ui": labels.get(lang, labels['en']), "language": lang}

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            if user["role"] not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator

def notify(user_id, message):
    con = db()
    con.execute("INSERT INTO notifications(user_id,message,created_at) VALUES(?,?,?)",
                (user_id, message, datetime.now().isoformat(timespec="seconds")))
    con.commit()
    con.close()

def allowed_file(filename):
    return "." in filename and filename.rsplit(".",1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/")
def home():
    con = db()
    services = con.execute("SELECT * FROM services WHERE active=1 ORDER BY department,name").fetchall()
    announcements = con.execute("SELECT * FROM announcements ORDER BY id DESC LIMIT 5").fetchall()
    con.close()
    return render_template("home.html", services=services, announcements=announcements)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name=request.form.get("name","").strip()
        email=request.form.get("email","").strip().lower()
        phone=request.form.get("phone","").strip()
        password=request.form.get("password","")
        if not name or not email or len(password)<8:
            flash("Enter all required details. Password must be at least 8 characters.", "danger")
            return render_template("register.html")
        con=db()
        try:
            con.execute("INSERT INTO users(name,email,phone,password,role,created_at) VALUES(?,?,?,?,?,?)",
                        (name,email,phone,generate_password_hash(password),"citizen",datetime.now().isoformat(timespec="seconds")))
            con.commit()
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("This email is already registered.", "danger")
        finally: con.close()
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        con=db(); user=con.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone(); con.close()
        if user and check_password_hash(user["password"],password):
            session.clear(); session["user_id"]=user["id"]
            flash("Welcome back, "+user["name"]+".","success")
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.","danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear(); flash("You have been logged out.","info")
    return redirect(url_for("home"))

@app.route("/dashboard")
@login_required
def dashboard():
    user=current_user(); con=db()
    if user["role"]=="citizen":
        apps=con.execute("""SELECT a.*,s.name service_name FROM applications a JOIN services s ON s.id=a.service_id
                            WHERE a.citizen_id=? ORDER BY a.id DESC""",(user["id"],)).fetchall()
    elif user["role"]=="officer":
        apps=con.execute("""SELECT a.*,s.name service_name,u.name citizen_name FROM applications a
                            JOIN services s ON s.id=a.service_id JOIN users u ON u.id=a.citizen_id
                            WHERE (a.assigned_officer=? OR a.assigned_officer IS NULL) AND s.department=? ORDER BY a.id DESC""",(user["id"],user["department"])).fetchall()
    elif user["role"]=="government_officer":
        apps=con.execute("""SELECT a.*,s.name service_name,u.name citizen_name FROM applications a
                            JOIN services s ON s.id=a.service_id JOIN users u ON u.id=a.citizen_id
                            WHERE a.status='Forwarded for Approval' AND s.department=? ORDER BY a.forwarded_at ASC""",(user['department'],)).fetchall()
    else:
        apps=con.execute("""SELECT a.*,s.name service_name,u.name citizen_name FROM applications a
                            JOIN services s ON s.id=a.service_id JOIN users u ON u.id=a.citizen_id
                            ORDER BY a.id DESC LIMIT 100""").fetchall()
    notices=con.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 10",(user["id"],)).fetchall()
    services=con.execute("SELECT * FROM services ORDER BY department,name").fetchall() if user["role"]=="admin" else []
    officers=con.execute("SELECT id,name,email,department FROM users WHERE role='officer' ORDER BY name").fetchall() if user["role"]=="admin" else []
    government_officers=con.execute("SELECT id,name,email,department FROM users WHERE role='government_officer' ORDER BY name").fetchall() if user["role"]=="admin" else []
    appointment_rows=con.execute("SELECT a.*,u.name citizen_name,u.email citizen_email FROM appointments a JOIN users u ON u.id=a.user_id ORDER BY a.appointment_date,a.appointment_time").fetchall() if user["role"]=="admin" else []
    users_count=con.execute("SELECT COUNT(*) FROM users WHERE role='citizen'").fetchone()[0]
    pending=con.execute("SELECT COUNT(*) FROM applications WHERE status NOT IN ('Approved','Rejected')").fetchone()[0]
    timeline = {}
    checks = {}
    if user['role'] in ['citizen','officer','government_officer','admin'] and apps:
        ids=[a['id'] for a in apps]
        marks=','.join('?' for _ in ids)
        for row in con.execute(f"SELECT * FROM audit_logs WHERE application_id IN ({marks}) ORDER BY id DESC",ids).fetchall():
            timeline.setdefault(row['application_id'],[]).append(row)
        for row in con.execute(f"SELECT * FROM document_checks WHERE application_id IN ({marks})",ids).fetchall():
            checks[row['application_id']]=row
    con.close()
    return render_template("dashboard.html", user=user, applications=apps, notices=notices,
                           services=services, officers=officers, government_officers=government_officers, appointment_rows=appointment_rows,
                           users_count=users_count, pending=pending, timeline=timeline, checks=checks)

@app.route("/services")
def service_list():
    con=db(); services=con.execute("SELECT * FROM services WHERE active=1 ORDER BY department,name").fetchall(); con.close()
    return render_template("services.html",services=services)

@app.route("/apply/<int:service_id>", methods=["GET","POST"])
@login_required
@role_required("citizen")
def apply(service_id):
    con=db(); service=con.execute("SELECT * FROM services WHERE id=? AND active=1",(service_id,)).fetchone(); con.close()
    if not service: abort(404)
    if request.method=="POST":
        applicant=request.form.get("applicant_name","").strip()
        details=request.form.get("details","").strip()
        rto_fields = {}
        if service['department'] == 'RTO Department':
            rto_fields = {
                'date_of_birth': request.form.get('date_of_birth','').strip(),
                'service_reference': request.form.get('service_reference','').strip(),
                'vehicle_number': request.form.get('vehicle_number','').strip().upper(),
                'vehicle_class': request.form.get('vehicle_class','').strip(),
                'preferred_test_date': request.form.get('preferred_test_date','').strip(),
                'rto_office': request.form.get('rto_office','').strip()
            }
            details = details + "\n\nRTO DETAILS\n" + "\n".join(f"{k.replace('_',' ').title()}: {v}" for k,v in rto_fields.items() if v)
        f=request.files.get("document")
        if not applicant or not details:
            flash("Please complete all required fields.","danger")
            return render_template("apply.html",service=service, is_rto=(service['department'] == 'RTO Department'))
        saved=None
        if f and f.filename:
            if not allowed_file(f.filename):
                flash("Only PDF, JPG and PNG files are allowed.","danger")
                return render_template("apply.html",service=service, is_rto=(service['department'] == 'RTO Department'))
            ext=f.filename.rsplit(".",1)[1].lower()
            saved=secure_filename(uuid.uuid4().hex+"."+ext)
            f.save(os.path.join(UPLOAD_FOLDER,saved))
        number="DS"+datetime.now().strftime("%y%m%d")+uuid.uuid4().hex[:6].upper()
        now=datetime.now().isoformat(timespec="seconds")
        con=db()
        cur=con.execute("""INSERT INTO applications(application_no,citizen_id,service_id,applicant_name,details,document_name,status,created_at,updated_at)
                       VALUES(?,?,?,?,?,?, 'Submitted',?,?)""",
                    (number,session["user_id"],service_id,applicant,details,saved,now,now))
        con.execute("INSERT INTO audit_logs(application_id,actor_id,action,note,created_at) VALUES(?,?,?,?,?)",
                    (cur.lastrowid,session['user_id'],'Application submitted','Application received by DigiSeva demo portal',now))
        con.commit(); con.close()
        flash("Application submitted. Your application ID is "+number,"success")
        return redirect(url_for("dashboard"))
    return render_template("apply.html",service=service, is_rto=(service['department'] == 'RTO Department'))

@app.route("/track", methods=["GET","POST"])
def track():
    result=None
    if request.method=="POST":
        number=request.form.get("application_no","").strip().upper()
        con=db()
        result=con.execute("""SELECT a.*,s.name service_name FROM applications a JOIN services s ON s.id=a.service_id
                              WHERE a.application_no=?""",(number,)).fetchone()
        history = con.execute("SELECT l.*,u.name actor_name,u.role actor_role FROM audit_logs l LEFT JOIN users u ON u.id=l.actor_id WHERE l.application_id=? ORDER BY l.id", (result['id'],)).fetchall() if result else []
        con.close()
        if not result: flash("No application found with that ID.","warning")
    else:
        history=[]
    return render_template("track.html",result=result,history=history)

@app.route("/officer/application/<int:app_id>", methods=["POST"])
@login_required
@role_required("officer")
def update_application(app_id):
    status=request.form.get("status")
    note=request.form.get("officer_note","").strip()
    allowed = ["Under Review", "Documents Required", "Forwarded for Approval"]
    if status not in allowed: abort(400)
    con=db(); application=con.execute("SELECT * FROM applications WHERE id=?",(app_id,)).fetchone()
    if not application: con.close(); abort(404)
    user=current_user()
    service=con.execute("SELECT department FROM services WHERE id=?",(application['service_id'],)).fetchone()
    if not service or service['department'] != user['department']:
        con.close(); abort(403)
    if application["assigned_officer"] not in (None,user["id"]): con.close(); abort(403)
    if application['status'] in ['Approved','Rejected']:
        con.close(); abort(403)
    now=datetime.now().isoformat(timespec="seconds")
    forwarded = now if status == "Forwarded for Approval" else application['forwarded_at']
    con.execute("UPDATE applications SET status=?,officer_note=?,assigned_officer=?,forwarded_at=?,updated_at=? WHERE id=?",
                (status,note,user["id"],forwarded,now,app_id))
    con.execute("INSERT INTO audit_logs(application_id,actor_id,action,note,created_at) VALUES(?,?,?,?,?)",
                (app_id,user['id'],status,note,now))
    citizen_id=application["citizen_id"]; number=application["application_no"]
    con.commit(); con.close()
    notify(citizen_id,f"Application {number}: {status}. {note}")
    flash("Application workflow updated.","success")
    return redirect(url_for("dashboard"))

@app.route("/government/application/<int:app_id>", methods=["POST"])
@login_required
@role_required("government_officer")
def government_decision(app_id):
    status=request.form.get("status")
    note=request.form.get("officer_note","").strip()
    if status not in ["Approved", "Rejected", "Documents Required"]: abort(400)
    con=db(); application=con.execute("SELECT * FROM applications WHERE id=?",(app_id,)).fetchone()
    if not application: con.close(); abort(404)
    user=current_user()
    service=con.execute("SELECT department FROM services WHERE id=?",(application['service_id'],)).fetchone()
    if application['status'] != 'Forwarded for Approval' or not service or service['department'] != user['department']:
        con.close(); flash("This application is not in your department's approval queue.","warning"); return redirect(url_for('dashboard'))
    now=datetime.now().isoformat(timespec="seconds")
    con.execute("UPDATE applications SET status=?,officer_note=?,final_decision_by=?,updated_at=? WHERE id=?",
                (status,note,user['id'],now,app_id))
    con.execute("INSERT INTO audit_logs(application_id,actor_id,action,note,created_at) VALUES(?,?,?,?,?)",
                (app_id,user['id'],"Final decision: "+status,note,now))
    citizen_id=application['citizen_id']; number=application['application_no']
    con.commit(); con.close()
    notify(citizen_id,f"Government approval update for {number}: {status}. {note}")
    flash("Final decision recorded and citizen notified.","success")
    return redirect(url_for('dashboard'))

@app.route("/government/document/<int:app_id>", methods=["POST"])
@login_required
@role_required("officer", "government_officer")
def verify_document(app_id):
    status=request.form.get('document_status')
    note=request.form.get('document_note','').strip()
    if status not in ['Verified','Correction Required','Rejected']: abort(400)
    con=db(); app_row=con.execute("SELECT * FROM applications WHERE id=?",(app_id,)).fetchone()
    if not app_row: con.close(); abort(404)
    user=current_user()
    service = con.execute("SELECT department FROM services WHERE id=?",(app_row['service_id'],)).fetchone()
    if user['role'] == 'officer' and (not service or service['department'] != user['department']):
        con.close(); abort(403)
    if user['role'] == 'government_officer' and (not service or service['department'] != user['department'] or app_row['status'] != 'Forwarded for Approval'):
        con.close(); abort(403)
    now=datetime.now().isoformat(timespec='seconds')
    con.execute("INSERT INTO document_checks(application_id,document_label,status,note,checked_by,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(application_id,document_label) DO UPDATE SET status=excluded.status,note=excluded.note,checked_by=excluded.checked_by,updated_at=excluded.updated_at",
                (app_id,'Uploaded supporting document',status,note,user['id'],now))
    con.execute("INSERT INTO audit_logs(application_id,actor_id,action,note,created_at) VALUES(?,?,?,?,?)",
                (app_id,user['id'],'Document '+status,note,now))
    con.commit(); con.close()
    notify(app_row['citizen_id'],f"Document review for {app_row['application_no']}: {status}. {note}")
    flash('Document verification saved.','success'); return redirect(url_for('dashboard'))

@app.route("/appointments", methods=["GET","POST"])
@login_required
@role_required("citizen")
def appointments():
    con=db()
    if request.method=='POST':
        department=request.form.get('department','').strip(); purpose=request.form.get('purpose','').strip()
        date=request.form.get('appointment_date',''); time=request.form.get('appointment_time','')
        if department and purpose and date and time:
            con.execute("INSERT INTO appointments(user_id,department,purpose,appointment_date,appointment_time,created_at) VALUES(?,?,?,?,?,?)",
                        (session['user_id'],department,purpose,date,time,datetime.now().isoformat(timespec='seconds')))
            con.commit(); flash('Appointment request submitted. This is a demo request, not a confirmed government appointment.','success')
        else: flash('Complete all appointment details.','danger')
    rows=con.execute("SELECT * FROM appointments WHERE user_id=? ORDER BY appointment_date DESC,appointment_time DESC",(session['user_id'],)).fetchall()
    con.close(); return render_template('appointments.html',appointments=rows)

@app.route('/admin/appointment/<int:appointment_id>', methods=['POST'])
@login_required
@role_required('admin')
def update_appointment(appointment_id):
    status=request.form.get('status')
    if status not in ['Confirmed','Reschedule Requested','Completed','Cancelled']: abort(400)
    con=db(); row=con.execute('SELECT * FROM appointments WHERE id=?',(appointment_id,)).fetchone()
    if not row: con.close(); abort(404)
    con.execute('UPDATE appointments SET status=? WHERE id=?',(status,appointment_id))
    con.commit(); con.close()
    notify(row['user_id'],f"Your DigiSeva appointment request status is now: {status}.")
    flash('Appointment request updated and citizen notified.','success')
    return redirect(url_for('dashboard'))


@app.route('/rto/challan', methods=['GET','POST'])
def rto_challan():
    result = None
    searched = False
    if request.method == 'POST':
        vehicle_number = request.form.get('vehicle_number','').strip().upper()
        con = db()
        result = con.execute('SELECT * FROM demo_challans WHERE vehicle_number=?',(vehicle_number,)).fetchall()
        con.close()
        searched = True
    return render_template('rto_challan.html', results=result, searched=searched)

@app.route('/rto/appointments')
@login_required
@role_required('citizen')
def rto_appointments():
    return redirect(url_for('appointments'))

@app.route('/language/<lang>')
def set_language(lang):
    if lang not in ['en','kn','hi']: abort(404)
    session['language']=lang
    return redirect(request.referrer or url_for('home'))

@app.route("/admin/officers", methods=["POST"])
@login_required
@role_required("admin")
def create_officer():
    name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower()
    dept=request.form.get("department","").strip(); password=request.form.get("password","")
    if not all([name,email,dept]) or len(password)<8:
        flash("Provide all officer details. Password must be at least 8 characters.","danger")
    else:
        con=db()
        try:
            con.execute("INSERT INTO users(name,email,password,role,department,created_at) VALUES(?,?,?,?,?,?)",
                        (name,email,generate_password_hash(password),"officer",dept,datetime.now().isoformat(timespec="seconds")))
            con.commit(); flash("Officer account created.","success")
        except sqlite3.IntegrityError: flash("Email already exists.","danger")
        finally: con.close()
    return redirect(url_for("dashboard"))

@app.route("/admin/government-officers", methods=["POST"])
@login_required
@role_required("admin")
def create_government_officer():
    name=request.form.get('name','').strip(); email=request.form.get('email','').strip().lower()
    dept=request.form.get('department','').strip(); password=request.form.get('password','')
    if not all([name,email,dept]) or len(password)<8:
        flash('Provide all government officer details. Password must be at least 8 characters.','danger')
    else:
        con=db()
        try:
            con.execute("INSERT INTO users(name,email,password,role,department,created_at) VALUES(?,?,?,?,?,?)",
                        (name,email,generate_password_hash(password),'government_officer',dept,datetime.now().isoformat(timespec='seconds')))
            con.commit(); flash('Government approval officer account created.','success')
        except sqlite3.IntegrityError: flash('Email already exists.','danger')
        finally: con.close()
    return redirect(url_for('dashboard'))

@app.route("/admin/services", methods=["POST"])
@login_required
@role_required("admin")
def create_service():
    department=request.form.get("department","").strip()
    name=request.form.get("name","").strip()
    requirements=request.form.get("requirements","").strip()
    if department and name and requirements:
        con=db(); con.execute("INSERT INTO services(department,name,requirements) VALUES(?,?,?)",(department,name,requirements)); con.commit(); con.close()
        flash("Service added.","success")
    else: flash("Complete all service fields.","danger")
    return redirect(url_for("dashboard"))

@app.route("/admin/service/<int:service_id>/toggle", methods=["POST"])
@login_required
@role_required("admin")
def toggle_service(service_id):
    con=db(); con.execute("UPDATE services SET active=CASE active WHEN 1 THEN 0 ELSE 1 END WHERE id=?",(service_id,)); con.commit(); con.close()
    flash("Service visibility updated.","success"); return redirect(url_for("dashboard"))

@app.route("/admin/announcement", methods=["POST"])
@login_required
@role_required("admin")
def announcement():
    title=request.form.get("title","").strip(); body=request.form.get("body","").strip()
    if title and body:
        con=db(); con.execute("INSERT INTO announcements(title,body,created_at,author_id) VALUES(?,?,?,?)",
                              (title,body,datetime.now().isoformat(timespec="seconds"),session["user_id"])); con.commit(); con.close()
        flash("Announcement published.","success")
    else: flash("Enter announcement title and message.","danger")
    return redirect(url_for("dashboard"))

@app.route("/notifications/read")
@login_required
def read_notifications():
    con=db(); con.execute("UPDATE notifications SET is_read=1 WHERE user_id=?",(session["user_id"],)); con.commit(); con.close()
    return redirect(url_for("dashboard"))

@app.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    user=current_user()
    con=db()
    row=con.execute("SELECT citizen_id FROM applications WHERE document_name=?",(filename,)).fetchone()
    con.close()
    if not row or (user["role"]=="citizen" and row["citizen_id"]!=user["id"]):
        abort(404)
    return send_from_directory(UPLOAD_FOLDER,filename,as_attachment=True)

@app.route("/certificate/<int:app_id>")
@login_required
def certificate(app_id):
    user=current_user(); con=db()
    a=con.execute("""SELECT a.*,s.name service_name,u.name citizen_name FROM applications a
                     JOIN services s ON s.id=a.service_id JOIN users u ON u.id=a.citizen_id WHERE a.id=?""",(app_id,)).fetchone()
    con.close()
    if not a or a["status"]!="Approved" or (user["role"]=="citizen" and a["citizen_id"]!=user["id"]):
        abort(403)
    buf=BytesIO(); c=canvas.Canvas(buf,pagesize=A4); w,h=A4
    c.setTitle("DigiSeva Approval Certificate")
    c.setFont("Helvetica-Bold",20); c.drawCentredString(w/2,h-100,"DIGISEVA - DIGITAL SERVICE PORTAL")
    c.setFont("Helvetica-Bold",16); c.drawCentredString(w/2,h-155,"SERVICE APPROVAL CERTIFICATE")
    c.setFont("Helvetica",11)
    lines=[f"Application ID: {a['application_no']}",f"Applicant Name: {a['applicant_name']}",
           f"Service: {a['service_name']}",f"Department: {a['service_name']}",
           f"Approval Date: {a['updated_at'][:10]}","",
           "This document confirms that the above application has been marked",
           "APPROVED in the DigiSeva demonstration portal."]
    y=h-220
    for line in lines: c.drawString(85,y,line); y-=28
    c.setFont("Helvetica-Oblique",9); c.drawString(85,90,"Demo certificate only. Official validity requires authorized department integration.")
    c.save(); buf.seek(0)
    response=make_response(buf.read()); response.headers["Content-Type"]="application/pdf"
    response.headers["Content-Disposition"]=f"attachment; filename={a['application_no']}_certificate.pdf"
    return response

@app.route("/reports")
@login_required
@role_required("admin","officer","government_officer")
def reports():
    con=db()
    counts=con.execute("SELECT status,COUNT(*) total FROM applications GROUP BY status").fetchall()
    total=con.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    departments=con.execute("SELECT s.department,COUNT(*) total FROM applications a JOIN services s ON s.id=a.service_id GROUP BY s.department ORDER BY total DESC").fetchall()
    appointments_total=con.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
    grievances=con.execute("SELECT COUNT(*) FROM applications a JOIN services s ON s.id=a.service_id WHERE s.name='Public Grievance'").fetchone()[0]
    rto_total=con.execute("SELECT COUNT(*) FROM applications a JOIN services s ON s.id=a.service_id WHERE s.department='RTO Department'").fetchone()[0]
    rto_pending=con.execute("SELECT COUNT(*) FROM applications a JOIN services s ON s.id=a.service_id WHERE s.department='RTO Department' AND a.status NOT IN ('Approved','Rejected')").fetchone()[0]
    con.close()
    return render_template("reports.html",counts=counts,total=total,departments=departments,appointments_total=appointments_total,grievances=grievances,rto_total=rto_total,rto_pending=rto_pending)

@app.errorhandler(403)
def forbidden(e): return render_template("error.html",code=403,message="You do not have permission to access this page."),403
@app.errorhandler(404)
def not_found(e): return render_template("error.html",code=404,message="The requested page was not found."),404
@app.errorhandler(413)
def too_large(e): return render_template("error.html",code=413,message="File too large. Maximum upload size is 10 MB."),413

init_db()
if __name__ == "__main__":
    app.run(debug=True)
