"""
CivicPulse - Smart Civic Complaint Management System
Python/Flask Backend API
"""

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os, uuid, random, string
from datetime import datetime, timedelta
from functools import wraps

app = Flask(__name__)

# ── Configuration ───────────────────────────────────────────────────
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'civic-pulse-secret-2024')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///civicpulse.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['JWT_SECRET_KEY'] = os.environ.get('JWT_SECRET', 'jwt-civic-secret-2024')
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=24)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB max upload
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

CORS(app)
db = SQLAlchemy(app)
jwt = JWTManager(app)

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ── Models ──────────────────────────────────────────────────────────
class User(db.Model):
    __tablename__ = 'users'
    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(120), nullable=False)
    email       = db.Column(db.String(200), unique=True, nullable=False)
    password    = db.Column(db.String(256), nullable=False)
    phone       = db.Column(db.String(20))
    role        = db.Column(db.String(20), default='citizen')  # citizen | admin
    district    = db.Column(db.String(100))
    state       = db.Column(db.String(100))
    is_active   = db.Column(db.Boolean, default=True)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    complaints  = db.relationship('Complaint', backref='user', lazy=True)

    def to_dict(self):
        return {
            'id': self.id, 'name': self.name, 'email': self.email,
            'phone': self.phone, 'role': self.role,
            'district': self.district, 'state': self.state,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat(),
        }


class Department(db.Model):
    __tablename__ = 'departments'
    id       = db.Column(db.Integer, primary_key=True)
    name     = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(50))   # roads, sanitation, water, electricity ...
    district = db.Column(db.String(100))
    state    = db.Column(db.String(100))
    head     = db.Column(db.String(120))
    email    = db.Column(db.String(200))
    phone    = db.Column(db.String(20))

    def to_dict(self):
        return {k: getattr(self, k) for k in
                ('id','name','category','district','state','head','email','phone')}


class Officer(db.Model):
    __tablename__ = 'officers'
    id            = db.Column(db.Integer, primary_key=True)
    name          = db.Column(db.String(120), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'))
    department    = db.relationship('Department', backref='officers')
    email         = db.Column(db.String(200))
    phone         = db.Column(db.String(20))
    district      = db.Column(db.String(100))
    is_active     = db.Column(db.Boolean, default=True)

    def to_dict(self):
        return {
            'id': self.id, 'name': self.name,
            'department': self.department.name if self.department else None,
            'department_id': self.department_id,
            'email': self.email, 'phone': self.phone,
            'district': self.district, 'is_active': self.is_active,
        }


class Complaint(db.Model):
    __tablename__ = 'complaints'
    id             = db.Column(db.String(20), primary_key=True)   # CMP-XXXXXX
    title          = db.Column(db.String(250), nullable=False)
    description    = db.Column(db.Text, nullable=False)
    category       = db.Column(db.String(50), nullable=False)
    state          = db.Column(db.String(100), nullable=False)
    district       = db.Column(db.String(100), nullable=False)
    area           = db.Column(db.String(150))
    latitude       = db.Column(db.Float)
    longitude      = db.Column(db.Float)
    status         = db.Column(db.String(30), default='Pending')  # Pending | In Progress | Resolved
    priority       = db.Column(db.String(20), default='medium')   # low | medium | high | urgent
    user_id        = db.Column(db.Integer, db.ForeignKey('users.id'))
    assigned_dept  = db.Column(db.String(150))
    assigned_officer_id = db.Column(db.Integer, db.ForeignKey('officers.id'), nullable=True)
    assigned_officer    = db.relationship('Officer', backref='complaints')
    images         = db.Column(db.Text)   # JSON list of filenames
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at     = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    remarks        = db.relationship('Remark', backref='complaint', cascade='all, delete-orphan')

    def to_dict(self):
        import json
        return {
            'id': self.id, 'title': self.title, 'description': self.description,
            'category': self.category, 'state': self.state, 'district': self.district,
            'area': self.area, 'latitude': self.latitude, 'longitude': self.longitude,
            'status': self.status, 'priority': self.priority,
            'user_id': self.user_id,
            'user_name': self.user.name if self.user else None,
            'assigned_dept': self.assigned_dept,
            'assigned_officer': self.assigned_officer.to_dict() if self.assigned_officer else None,
            'images': json.loads(self.images) if self.images else [],
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
            'remarks': [r.to_dict() for r in self.remarks],
        }


class Remark(db.Model):
    __tablename__ = 'remarks'
    id           = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.String(20), db.ForeignKey('complaints.id'))
    text         = db.Column(db.Text, nullable=False)
    author_id    = db.Column(db.Integer, db.ForeignKey('users.id'))
    author       = db.relationship('User')
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id, 'text': self.text,
            'author': self.author.name if self.author else 'Unknown',
            'created_at': self.created_at.isoformat(),
        }


# ── Helpers ─────────────────────────────────────────────────────────
CATEGORY_DEPT_MAP = {
    'roads':       'PWD Department',
    'sanitation':  'GHMC / Municipal Corp',
    'water':       'Water Board',
    'electricity': 'Electricity Dept',
    'drainage':    'Drainage Department',
    'parks':       'Parks & Recreation',
    'noise':       'Pollution Control Board',
    'other':       'Municipal Corporation',
}

def generate_complaint_id():
    suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f'CMP-{suffix}'

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def admin_required(fn):
    @wraps(fn)
    @jwt_required()
    def wrapper(*args, **kwargs):
        uid = get_jwt_identity()
        user = User.query.get(uid)
        if not user or user.role != 'admin':
            return jsonify({'error': 'Admin access required'}), 403
        return fn(*args, **kwargs)
    return wrapper


# ── Auth Routes ──────────────────────────────────────────────────────
@app.route('/api/auth/register', methods=['POST'])
def register():
    data = request.get_json()
    required = ['name', 'email', 'password']
    if not all(k in data for k in required):
        return jsonify({'error': 'Missing required fields'}), 400

    if User.query.filter_by(email=data['email']).first():
        return jsonify({'error': 'Email already registered'}), 409

    user = User(
        name=data['name'],
        email=data['email'],
        password=generate_password_hash(data['password']),
        phone=data.get('phone', ''),
        role=data.get('role', 'citizen'),
        district=data.get('district', ''),
        state=data.get('state', ''),
    )
    db.session.add(user)
    db.session.commit()

    token = create_access_token(identity=user.id)
    return jsonify({'token': token, 'user': user.to_dict()}), 201


@app.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json()
    user = User.query.filter_by(email=data.get('email')).first()

    if not user or not check_password_hash(user.password, data.get('password', '')):
        return jsonify({'error': 'Invalid email or password'}), 401

    if not user.is_active:
        return jsonify({'error': 'Account deactivated. Contact support.'}), 403

    token = create_access_token(identity=user.id)
    return jsonify({'token': token, 'user': user.to_dict()})


@app.route('/api/auth/me', methods=['GET'])
@jwt_required()
def me():
    uid = get_jwt_identity()
    user = User.query.get_or_404(uid)
    return jsonify(user.to_dict())


# ── Complaint Routes ─────────────────────────────────────────────────
@app.route('/api/complaints', methods=['GET'])
@jwt_required()
def get_complaints():
    uid = get_jwt_identity()
    user = User.query.get(uid)

    query = Complaint.query
    if user.role == 'citizen':
        query = query.filter_by(user_id=uid)

    # filters
    status   = request.args.get('status')
    category = request.args.get('category')
    district = request.args.get('district')
    priority = request.args.get('priority')
    search   = request.args.get('search', '')
    page_num = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))

    if status:   query = query.filter_by(status=status)
    if category: query = query.filter_by(category=category)
    if district: query = query.filter_by(district=district)
    if priority: query = query.filter_by(priority=priority)
    if search:
        like = f'%{search}%'
        query = query.filter(
            db.or_(Complaint.title.ilike(like), Complaint.id.ilike(like),
                   Complaint.description.ilike(like))
        )

    query = query.order_by(Complaint.created_at.desc())
    pag = query.paginate(page=page_num, per_page=per_page, error_out=False)

    return jsonify({
        'complaints': [c.to_dict() for c in pag.items],
        'total': pag.total, 'pages': pag.pages, 'page': page_num,
    })


@app.route('/api/complaints/<cid>', methods=['GET'])
@jwt_required()
def get_complaint(cid):
    c = Complaint.query.get_or_404(cid)
    uid = get_jwt_identity()
    user = User.query.get(uid)
    if user.role == 'citizen' and c.user_id != uid:
        return jsonify({'error': 'Access denied'}), 403
    return jsonify(c.to_dict())


@app.route('/api/complaints', methods=['POST'])
@jwt_required()
def create_complaint():
    uid = get_jwt_identity()
    data = request.get_json()

    required = ['title', 'description', 'category', 'state', 'district']
    if not all(k in data for k in required):
        return jsonify({'error': 'Missing required fields'}), 400

    # Auto-route to department
    dept = CATEGORY_DEPT_MAP.get(data['category'], 'Municipal Corporation')

    # Smart priority detection
    desc_lower = data['description'].lower()
    auto_priority = data.get('priority', 'medium')
    urgent_keywords = ['accident', 'dangerous', 'emergency', 'severe', 'critical', 'fire',
                       'flood', 'collapse', 'injury', 'urgent', 'immediate']
    if any(kw in desc_lower for kw in urgent_keywords):
        auto_priority = 'urgent'

    cid = generate_complaint_id()
    while Complaint.query.get(cid):
        cid = generate_complaint_id()

    complaint = Complaint(
        id=cid,
        title=data['title'],
        description=data['description'],
        category=data['category'],
        state=data['state'],
        district=data['district'],
        area=data.get('area', ''),
        latitude=data.get('latitude'),
        longitude=data.get('longitude'),
        priority=auto_priority,
        user_id=uid,
        assigned_dept=dept,
        images='[]',
    )
    db.session.add(complaint)
    db.session.commit()
    return jsonify(complaint.to_dict()), 201


@app.route('/api/complaints/<cid>', methods=['PATCH'])
@jwt_required()
def update_complaint(cid):
    uid = get_jwt_identity()
    user = User.query.get(uid)
    c = Complaint.query.get_or_404(cid)

    if user.role == 'citizen' and c.user_id != uid:
        return jsonify({'error': 'Access denied'}), 403

    data = request.get_json()
    admin_fields = ['status', 'assigned_officer_id', 'priority']

    if user.role == 'admin':
        for f in admin_fields:
            if f in data:
                setattr(c, f, data[f])
        if 'remark' in data and data['remark'].strip():
            r = Remark(complaint_id=cid, text=data['remark'].strip(), author_id=uid)
            db.session.add(r)

    # citizens can update description if still pending
    if user.role == 'citizen' and c.status == 'Pending':
        if 'description' in data: c.description = data['description']
        if 'area' in data:        c.area = data['area']

    c.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(c.to_dict())


@app.route('/api/complaints/<cid>/images', methods=['POST'])
@jwt_required()
def upload_image(cid):
    import json
    uid = get_jwt_identity()
    c = Complaint.query.get_or_404(cid)
    if c.user_id != uid:
        return jsonify({'error': 'Access denied'}), 403

    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    if not allowed_file(file.filename):
        return jsonify({'error': 'File type not allowed'}), 400

    filename = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(path)

    images = json.loads(c.images or '[]')
    images.append(filename)
    c.images = json.dumps(images)
    db.session.commit()

    return jsonify({'filename': filename, 'images': images}), 201


@app.route('/api/complaints/<cid>', methods=['DELETE'])
@admin_required
def delete_complaint(cid):
    c = Complaint.query.get_or_404(cid)
    db.session.delete(c)
    db.session.commit()
    return jsonify({'message': 'Complaint deleted'})


# ── Admin Routes ─────────────────────────────────────────────────────
@app.route('/api/admin/stats', methods=['GET'])
@admin_required
def admin_stats():
    total    = Complaint.query.count()
    pending  = Complaint.query.filter_by(status='Pending').count()
    progress = Complaint.query.filter_by(status='In Progress').count()
    resolved = Complaint.query.filter_by(status='Resolved').count()
    urgent   = Complaint.query.filter_by(priority='urgent').filter(
                    Complaint.status != 'Resolved').count()
    citizens = User.query.filter_by(role='citizen').count()

    # Category breakdown
    cat_counts = {}
    for c in Complaint.query.all():
        cat_counts[c.category] = cat_counts.get(c.category, 0) + 1

    # District breakdown
    dist_counts = {}
    for c in Complaint.query.all():
        dist_counts[c.district] = dist_counts.get(c.district, 0) + 1

    return jsonify({
        'total': total, 'pending': pending, 'in_progress': progress,
        'resolved': resolved, 'urgent': urgent, 'citizens': citizens,
        'resolution_rate': round(resolved / total * 100, 1) if total else 0,
        'category_breakdown': cat_counts,
        'district_breakdown': dist_counts,
    })


@app.route('/api/admin/users', methods=['GET'])
@admin_required
def list_users():
    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify([u.to_dict() for u in users])


@app.route('/api/admin/users/<int:uid>/toggle', methods=['PATCH'])
@admin_required
def toggle_user(uid):
    u = User.query.get_or_404(uid)
    u.is_active = not u.is_active
    db.session.commit()
    return jsonify(u.to_dict())


# ── Officers Routes ──────────────────────────────────────────────────
@app.route('/api/officers', methods=['GET'])
@jwt_required()
def list_officers():
    officers = Officer.query.filter_by(is_active=True).all()
    return jsonify([o.to_dict() for o in officers])


@app.route('/api/officers', methods=['POST'])
@admin_required
def create_officer():
    data = request.get_json()
    o = Officer(
        name=data['name'],
        department_id=data.get('department_id'),
        email=data.get('email'),
        phone=data.get('phone'),
        district=data.get('district'),
    )
    db.session.add(o)
    db.session.commit()
    return jsonify(o.to_dict()), 201


# ── Departments Routes ───────────────────────────────────────────────
@app.route('/api/departments', methods=['GET'])
@jwt_required()
def list_departments():
    depts = Department.query.all()
    return jsonify([d.to_dict() for d in depts])


# ── Analytics Routes ─────────────────────────────────────────────────
@app.route('/api/analytics/monthly', methods=['GET'])
@admin_required
def monthly_analytics():
    from sqlalchemy import extract, func
    results = db.session.query(
        extract('year', Complaint.created_at).label('year'),
        extract('month', Complaint.created_at).label('month'),
        func.count(Complaint.id).label('total'),
        func.sum(db.case((Complaint.status == 'Resolved', 1), else_=0)).label('resolved'),
    ).group_by('year', 'month').order_by('year', 'month').all()

    return jsonify([{
        'year': int(r.year), 'month': int(r.month),
        'total': r.total, 'resolved': int(r.resolved or 0)
    } for r in results])


# ── Locations API ────────────────────────────────────────────────────
STATES_DATA = {
    "Telangana": {
        "districts": ["Hyderabad","Rangareddy","Medchal","Nalgonda","Warangal","Khammam"],
        "areas": {
            "Hyderabad": ["Banjara Hills","Jubilee Hills","Hitech City","Gachibowli","Kukatpally","LB Nagar"],
            "Rangareddy": ["Shamshabad","Rajendranagar","Nanakramguda"],
        }
    },
    "Maharashtra": {
        "districts": ["Mumbai","Pune","Nagpur","Nashik","Aurangabad"],
        "areas": {"Mumbai": ["Andheri","Bandra","Dadar","Kurla","Borivali"]}
    },
}

@app.route('/api/locations/states', methods=['GET'])
def get_states():
    return jsonify(list(STATES_DATA.keys()))

@app.route('/api/locations/districts/<state>', methods=['GET'])
def get_districts(state):
    return jsonify(STATES_DATA.get(state, {}).get('districts', []))

@app.route('/api/locations/areas/<state>/<district>', methods=['GET'])
def get_areas(state, district):
    return jsonify(STATES_DATA.get(state, {}).get('areas', {}).get(district, []))


# ── Seed Data ────────────────────────────────────────────────────────
def seed_db():
    if User.query.count() == 0:
        admin = User(
            name='Admin Officer', email='admin@civic.gov',
            password=generate_password_hash('admin123'),
            role='admin', district='Hyderabad', state='Telangana'
        )
        citizen = User(
            name='Ravi Shankar', email='ravi@gmail.com',
            password=generate_password_hash('ravi123'),
            role='citizen', district='Hyderabad', state='Telangana'
        )
        db.session.add_all([admin, citizen])
        db.session.commit()

    if Department.query.count() == 0:
        depts = [
            Department(name='PWD Department', category='roads', district='Hyderabad', state='Telangana'),
            Department(name='GHMC', category='sanitation', district='Hyderabad', state='Telangana'),
            Department(name='HMWSSB', category='water', district='Hyderabad', state='Telangana'),
            Department(name='TSSPDCL', category='electricity', district='Hyderabad', state='Telangana'),
        ]
        db.session.add_all(depts)
        db.session.commit()

    if Officer.query.count() == 0:
        officers = [
            Officer(name='Rajesh Kumar', department_id=1, district='Hyderabad', email='rajesh@pwd.gov', phone='9100000001'),
            Officer(name='Sunita Sharma', department_id=2, district='Hyderabad', email='sunita@ghmc.gov', phone='9100000002'),
            Officer(name='Pradeep Nair', department_id=3, district='Hyderabad', email='pradeep@hmwssb.gov', phone='9100000003'),
            Officer(name='Anita Rao', department_id=4, district='Hyderabad', email='anita@tsspdcl.gov', phone='9100000004'),
        ]
        db.session.add_all(officers)
        db.session.commit()


# ── Error Handlers ───────────────────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Resource not found'}), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'Internal server error'}), 500


# ── Health Check ─────────────────────────────────────────────────────
@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok', 'service': 'CivicPulse API', 'version': '1.0.0'})


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        seed_db()
        print("✅ CivicPulse DB initialized with seed data")
    app.run(debug=True, port=5000)
