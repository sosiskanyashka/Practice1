import os
from datetime import datetime, date, time as dt_time
from functools import wraps
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config['SECRET_KEY'] = 'velvet-secret-2026'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///velvet.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='client')  

    appointments_as_client = db.relationship('Appointment', foreign_keys='Appointment.client_id', backref='client', lazy=True)
    appointments_as_master = db.relationship('Appointment', foreign_keys='Appointment.master_id', backref='master', lazy=True)
    reviews = db.relationship('Review', backref='client_review', lazy=True)
    services_offered = db.relationship('MasterService', backref='master_rel', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Service(db.Model):
    __tablename__ = 'services'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    duration_min = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Float, nullable=False)

    masters = db.relationship('MasterService', backref='service_rel', lazy=True)
    appointments = db.relationship('Appointment', backref='service_ref', lazy=True)


class MasterService(db.Model):
    """Связь многие-ко-многим: какие мастера какие услуги оказывают"""
    __tablename__ = 'master_services'
    id = db.Column(db.Integer, primary_key=True)
    master_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    service_id = db.Column(db.Integer, db.ForeignKey('services.id'), nullable=False)

    __table_args__ = (db.UniqueConstraint('master_id', 'service_id'),)


class Appointment(db.Model):
    __tablename__ = 'appointments'
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    master_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    service_id = db.Column(db.Integer, db.ForeignKey('services.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    time_slot = db.Column(db.String(5), nullable=False)  
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Review(db.Model):
    __tablename__ = 'reviews'
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    appointment_id = db.Column(db.Integer, db.ForeignKey('appointments.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)



def init_db():
    with app.app_context():
        db.create_all()
        if User.query.count() == 0:
            masters = [
                {'name': 'Анна Смирнова', 'email': 'anna@velvet.ru', 'phone': '+7-900-111-11-11'},
                {'name': 'Елена Козлова', 'email': 'elena@velvet.ru', 'phone': '+7-900-222-22-22'},
                {'name': 'Мария Петрова', 'email': 'maria@velvet.ru', 'phone': '+7-900-333-33-33'},
            ]
            for m in masters:
                u = User(name=m['name'], email=m['email'], phone=m['phone'], role='master')
                u.set_password('master123')
                db.session.add(u)
            db.session.commit()

            services = [
                ('Стрижка женская', 'hair', 60, 2500),
                ('Окрашивание волос', 'hair', 120, 5000),
                ('Укладка', 'hair', 45, 1800),
                ('Маникюр классический', 'nails', 60, 1500),
                ('Маникюр с покрытием', 'nails', 90, 2500),
                ('Педикюр', 'nails', 75, 2000),
                ('Чистка лица', 'cosmetics', 90, 3500),
                ('Пилинг', 'cosmetics', 45, 2000),
                ('Ламинирование бровей', 'brows_lashes', 60, 2200),
                ('Наращивание ресниц', 'brows_lashes', 120, 4000),
            ]
            for name, cat, dur, price in services:
                db.session.add(Service(name=name, category=cat, duration_min=dur, price=price))
            db.session.commit()

            masters_db = User.query.filter_by(role='master').all()
            services_db = Service.query.all()
            for s in services_db:
                if s.category in ('hair', 'brows_lashes'):
                    db.session.add(MasterService(master_id=masters_db[0].id, service_id=s.id))
            for s in services_db:
                if s.category == 'nails':
                    db.session.add(MasterService(master_id=masters_db[1].id, service_id=s.id))
            for s in services_db:
                if s.category in ('cosmetics', 'brows_lashes'):
                    db.session.add(MasterService(master_id=masters_db[2].id, service_id=s.id))
            db.session.commit()

init_db()


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401
        return f(*args, **kwargs)
    return decorated

def get_current_user():
    if 'user_id' in session:
        return User.query.get(session['user_id'])
    return None

def get_available_slots(date_str, master_id, duration_min=60):
    work_start = 9  
    work_end = 19   
    all_slots = []
    current = work_start
    while current + duration_min / 60 <= work_end:
        h = current
        m = 0 if current == int(current) else 30
        slot = f"{int(h):02d}:{int(m):02d}"
        all_slots.append(slot)
        current += 0.5

    booked = Appointment.query.filter_by(
        master_id=master_id,
        date=datetime.strptime(date_str, '%Y-%m-%d').date()
    ).filter(Appointment.status != 'cancelled').all()

    booked_slots = {a.time_slot for a in booked}
    available = []
    for slot in all_slots:
        slot_dt = datetime.strptime(slot, '%H:%M')
        conflict = False
        for b in booked:
            b_dt = datetime.strptime(b.time_slot, '%H:%M')
            svc = Service.query.get(b.service_id)
            b_end = b_dt + __import__('datetime').timedelta(minutes=svc.duration_min)
            s_end = slot_dt + __import__('datetime').timedelta(minutes=duration_min)
            if slot_dt < b_end and s_end > b_dt:
                conflict = True
                break
        if not conflict:
            available.append(slot)
    return available



@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.get_json()
    name = data.get('name', '').strip()
    email = data.get('email', '').strip().lower()
    phone = data.get('phone', '').strip()
    password = data.get('password', '')

    if not name or not email or not password:
        return jsonify({'error': 'Заполните все обязательные поля'}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'Email уже зарегистрирован'}), 409

    user = User(name=name, email=email, phone=phone, role='client')
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    session['user_id'] = user.id
    session['user_role'] = user.role
    session['user_name'] = user.name

    return jsonify({'message': 'Регистрация успешна', 'user': {'id': user.id, 'name': user.name, 'role': user.role}})

@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        return jsonify({'error': 'Неверный email или пароль'}), 401

    session['user_id'] = user.id
    session['user_role'] = user.role
    session['user_name'] = user.name

    return jsonify({'message': 'Вход выполнен', 'user': {'id': user.id, 'name': user.name, 'role': user.role}})

@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.clear()
    return jsonify({'message': 'Выход выполнен'})

@app.route('/api/me')
def api_me():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Не авторизован'}), 401
    return jsonify({
        'id': user.id,
        'name': user.name,
        'email': user.email,
        'phone': user.phone,
        'role': user.role
    })

@app.route('/api/services')
def api_services():
    category = request.args.get('category')
    query = Service.query
    if category:
        query = query.filter_by(category=category)
    services = query.all()
    return jsonify([{
        'id': s.id, 'name': s.name, 'category': s.category,
        'duration_min': s.duration_min, 'price': s.price
    } for s in services])

@app.route('/api/masters/<int:service_id>')
def api_masters_for_service(service_id):
    ms = MasterService.query.filter_by(service_id=service_id).all()
    masters = []
    for m in ms:
        u = User.query.get(m.master_id)
        masters.append({'id': u.id, 'name': u.name})
    return jsonify(masters)

@app.route('/api/slots')
def api_slots():
    master_id = request.args.get('master_id', type=int)
    date_str = request.args.get('date')
    service_id = request.args.get('service_id', type=int)
    if not master_id or not date_str or not service_id:
        return jsonify({'error': 'Нужны master_id, date, service_id'}), 400

    service = Service.query.get(service_id)
    slots = get_available_slots(date_str, master_id, service.duration_min)
    return jsonify(slots)

@app.route('/api/appointments', methods=['GET', 'POST'])
@login_required
def api_appointments():
    user = get_current_user()

    if request.method == 'POST':
        data = request.get_json()
        master_id = data.get('master_id')
        service_id = data.get('service_id')
        date_str = data.get('date')
        time_slot = data.get('time_slot')

        if not all([master_id, service_id, date_str, time_slot]):
            return jsonify({'error': 'Заполните все поля'}), 400

        appt = Appointment.query.filter_by(
            master_id=master_id,
            date=datetime.strptime(date_str, '%Y-%m-%d').date(),
            time_slot=time_slot
        ).filter(Appointment.status != 'cancelled').first()
        if appt:
            return jsonify({'error': 'Это время уже занято'}), 409

        appointment = Appointment(
            client_id=user.id,
            master_id=master_id,
            service_id=service_id,
            date=datetime.strptime(date_str, '%Y-%m-%d').date(),
            time_slot=time_slot,
            status='pending'
        )
        db.session.add(appointment)
        db.session.commit()
        return jsonify({'message': 'Запись создана', 'id': appointment.id}), 201
    if user.role == 'client':
        appts = Appointment.query.filter_by(client_id=user.id).order_by(Appointment.date.desc(), Appointment.time_slot).all()
    else:
        appts = Appointment.query.filter_by(master_id=user.id).order_by(Appointment.date.desc(), Appointment.time_slot).all()

    result = []
    for a in appts:
        result.append({
            'id': a.id,
            'date': a.date.isoformat(),
            'time_slot': a.time_slot,
            'status': a.status,
            'service': {'id': a.service_ref.id, 'name': a.service_ref.name, 'price': a.service_ref.price},
            'client': {'id': a.client.id, 'name': a.client.name} if user.role == 'master' else None,
            'master': {'id': a.master.id, 'name': a.master.name} if user.role == 'client' else None,
        })
    return jsonify(result)

@app.route('/api/appointments/<int:appt_id>', methods=['PUT'])
@login_required
def api_update_appointment(appt_id):
    user = get_current_user()
    appointment = Appointment.query.get_or_404(appt_id)
    data = request.get_json()
    action = data.get('action')

    if user.role == 'client' and appointment.client_id != user.id:
        return jsonify({'error': 'Нет доступа'}), 403
    if user.role == 'master' and appointment.master_id != user.id:
        return jsonify({'error': 'Нет доступа'}), 403

    if action == 'cancel':
        appointment.status = 'cancelled'
    elif action == 'confirm' and user.role == 'master':
        appointment.status = 'confirmed'
    elif action == 'complete' and user.role == 'master':
        appointment.status = 'completed'
    else:
        return jsonify({'error': 'Неизвестное действие'}), 400

    db.session.commit()
    return jsonify({'message': 'Статус обновлён'})

@app.route('/api/reviews', methods=['POST'])
@login_required
def api_create_review():
    user = get_current_user()
    if user.role != 'client':
        return jsonify({'error': 'Только клиенты'}), 403

    data = request.get_json()
    appointment_id = data.get('appointment_id')
    rating = data.get('rating')
    comment = data.get('comment', '')

    if not appointment_id or not rating:
        return jsonify({'error': 'Нужны appointment_id и rating'}), 400

    appt = Appointment.query.get(appointment_id)
    if not appt or appt.client_id != user.id:
        return jsonify({'error': 'Запись не найдена'}), 404

    review = Review(client_id=user.id, appointment_id=appointment_id, rating=rating, comment=comment)
    db.session.add(review)
    db.session.commit()
    return jsonify({'message': 'Отзыв добавлен'}), 201

@app.route('/api/reviews/<int:master_id>')
def api_master_reviews(master_id):
    reviews = Review.query.join(Appointment).filter(Appointment.master_id == master_id).order_by(Review.created_at.desc()).limit(10).all()
    result = []
    for r in reviews:
        result.append({
            'rating': r.rating,
            'comment': r.comment,
            'client_name': r.client_review.name,
            'created_at': r.created_at.isoformat()
        })
    avg = db.session.query(db.func.avg(Review.rating)).join(Appointment).filter(Appointment.master_id == master_id).scalar()
    return jsonify({'reviews': result, 'average_rating': round(avg, 1) if avg else None})


@app.route('/api/master/services')
@login_required
def api_master_services():
    user = get_current_user()
    if user.role != 'master':
        return jsonify({'error': 'Только мастера'}), 403

    ms = MasterService.query.filter_by(master_id=user.id).all()
    services = []
    for m in ms:
        s = Service.query.get(m.service_id)
        services.append({'id': s.id, 'name': s.name, 'category': s.category, 'duration_min': s.duration_min, 'price': s.price})
    return jsonify(services)


if __name__ == '__main__':
    app.run(debug=True, port=5000)