from flask import Flask, render_template, redirect, url_for, flash, request
from flask_login import login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
from config import Config
import os

from extensions import db, login_manager

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
login_manager.init_app(app)
login_manager.login_view = 'login'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

from models import User, Pet, Location, Booking, Payment, Review, CheckInRecord, CheckOutRecord, OperationLog

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/')
def index():
    locations = Location.query.filter_by(available=True).all()
    return render_template('index.html', locations=locations)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        phone = request.form.get('phone')
        
        if User.query.filter_by(username=username).first():
            flash('用户名已存在', 'danger')
            return redirect(url_for('register'))
        
        if User.query.filter_by(email=email).first():
            flash('邮箱已被注册', 'danger')
            return redirect(url_for('register'))
        
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            phone=phone,
            role='user'
        )
        
        db.session.add(user)
        db.session.commit()
        
        flash('注册成功，请登录', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            next_page = request.args.get('next')
            flash('登录成功', 'success')
            return redirect(next_page or url_for('index'))
        else:
            flash('用户名或密码错误', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('已退出登录', 'info')
    return redirect(url_for('index'))

@app.route('/locations')
def locations():
    locations = Location.query.all()
    return render_template('locations.html', locations=locations)

@app.route('/location/<int:location_id>')
def location_detail(location_id):
    location = Location.query.get_or_404(location_id)
    reviews = Review.query.filter_by(location_id=location_id).all()
    return render_template('location_detail.html', location=location, reviews=reviews)

@app.route('/pets')
@login_required
def pets():
    pets = Pet.query.filter_by(owner_id=current_user.id).all()
    return render_template('pets.html', pets=pets)

@app.route('/pets/add', methods=['GET', 'POST'])
@login_required
def add_pet():
    if request.method == 'POST':
        name = request.form.get('name')
        species = request.form.get('species')
        breed = request.form.get('breed')
        age = request.form.get('age')
        weight = request.form.get('weight')
        notes = request.form.get('notes')
        
        pet = Pet(
            name=name,
            species=species,
            breed=breed,
            age=int(age) if age else None,
            weight=float(weight) if weight else None,
            notes=notes,
            owner_id=current_user.id
        )
        
        db.session.add(pet)
        db.session.commit()
        
        flash('宠物添加成功', 'success')
        return redirect(url_for('pets'))
    
    return render_template('add_pet.html')

@app.route('/booking/<int:location_id>', methods=['GET', 'POST'])
@login_required
def create_booking(location_id):
    location = Location.query.get_or_404(location_id)
    pets = Pet.query.filter_by(owner_id=current_user.id).all()
    
    if not pets:
        flash('请先添加宠物信息', 'warning')
        return redirect(url_for('add_pet'))
    
    if request.method == 'POST':
        pet_id = request.form.get('pet_id')
        check_in = request.form.get('check_in')
        check_out = request.form.get('check_out')
        service_type = request.form.get('service_type')
        notes = request.form.get('notes')
        
        check_in_date = datetime.strptime(check_in, '%Y-%m-%d').date()
        check_out_date = datetime.strptime(check_out, '%Y-%m-%d').date()
        
        if check_out_date <= check_in_date:
            flash('离店日期必须晚于入住日期', 'danger')
            return redirect(url_for('create_booking', location_id=location_id))
        
        days = (check_out_date - check_in_date).days
        price_per_day = location.price_per_day
        
        if service_type == 'premium':
            price_per_day = price_per_day * 1.5
        
        total_amount = days * price_per_day
        
        existing_bookings = Booking.query.filter(
            Booking.location_id == location_id,
            Booking.status.in_(['pending', 'confirmed', 'checked_in']),
            Booking.check_in < check_out_date,
            Booking.check_out > check_in_date
        ).all()
        
        if existing_bookings:
            flash('该档期已被预约，请选择其他日期', 'warning')
            return redirect(url_for('create_booking', location_id=location_id))
        
        booking = Booking(
            location_id=location_id,
            pet_id=pet_id,
            user_id=current_user.id,
            check_in=check_in_date,
            check_out=check_out_date,
            service_type=service_type,
            notes=notes,
            total_amount=total_amount,
            status='pending'
        )
        
        db.session.add(booking)
        db.session.commit()
        
        flash('预约创建成功，请完成支付', 'success')
        return redirect(url_for('booking_detail', booking_id=booking.id))
    
    return render_template('create_booking.html', location=location, pets=pets)

@app.route('/bookings')
@login_required
def bookings():
    if current_user.role == 'admin':
        user_bookings = Booking.query.all()
    else:
        user_bookings = Booking.query.filter_by(user_id=current_user.id).all()
    return render_template('bookings.html', bookings=user_bookings)

@app.route('/booking/<int:booking_id>')
@login_required
def booking_detail(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    
    if current_user.id != booking.user_id and current_user.role != 'admin':
        flash('无权访问该预约', 'danger')
        return redirect(url_for('bookings'))
    
    return render_template('booking_detail.html', booking=booking)

@app.route('/booking/<int:booking_id>/pay', methods=['POST'])
@login_required
def pay_booking(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    
    if current_user.id != booking.user_id:
        flash('无权操作', 'danger')
        return redirect(url_for('bookings'))
    
    if booking.status != 'pending':
        flash('该预约状态不允许支付', 'danger')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    payment_method = request.form.get('payment_method')
    
    payment = Payment(
        booking_id=booking_id,
        amount=booking.total_amount,
        payment_method=payment_method,
        status='paid',
        transaction_id=f'PY{datetime.now().strftime("%Y%m%d%H%M%S")}'
    )
    
    db.session.add(payment)
    booking.status = 'confirmed'
    db.session.commit()
    
    flash('支付成功，预约已确认', 'success')
    return redirect(url_for('booking_detail', booking_id=booking_id))

def log_operation(booking_id, action, details):
    log = OperationLog(
        booking_id=booking_id,
        user_id=current_user.id,
        action=action,
        details=details,
        ip_address=request.remote_addr
    )
    db.session.add(log)
    db.session.commit()

@app.route('/booking/<int:booking_id>/check-in', methods=['GET', 'POST'])
@login_required
def check_in(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    
    if current_user.role != 'admin':
        flash('只有管理员可以执行入住登记', 'danger')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    if booking.status != 'confirmed':
        flash('只有已确认的预约可以入住', 'danger')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    if request.method == 'GET':
        return render_template('check_in.html', booking=booking, datetime=datetime)
    
    health_check_normal = request.form.get('health_check_normal') == 'on'
    health_check_notes = request.form.get('health_check_notes', '')
    items_list = request.form.get('items_list', '')
    special_needs_confirmed = request.form.get('special_needs_confirmed') == 'on'
    special_needs_notes = request.form.get('special_needs_notes', '')
    owner_present = request.form.get('owner_present') == 'on'
    owner_signature = request.form.get('owner_signature') == 'on'
    notes = request.form.get('notes', '')
    
    check_in_time_str = request.form.get('check_in_time')
    if check_in_time_str:
        try:
            check_in_time = datetime.strptime(check_in_time_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            check_in_time = datetime.now()
    else:
        check_in_time = datetime.now()
    
    if not owner_signature:
        flash('请确认主人已签署寄养协议', 'danger')
        return render_template('check_in.html', booking=booking, datetime=datetime)
    
    if not health_check_notes:
        flash('请填写健康检查备注', 'danger')
        return render_template('check_in.html', booking=booking, datetime=datetime)
    
    check_in_record = CheckInRecord(
        booking_id=booking_id,
        admin_id=current_user.id,
        health_check_normal=health_check_normal,
        health_check_notes=health_check_notes,
        items_list=items_list,
        special_needs_confirmed=special_needs_confirmed,
        special_needs_notes=special_needs_notes,
        owner_present=owner_present,
        owner_signature=owner_signature,
        check_in_time=check_in_time,
        notes=notes
    )
    
    booking.status = 'checked_in'
    booking.actual_check_in = check_in_time
    
    db.session.add(check_in_record)
    
    log_operation(
        booking_id=booking_id,
        action='check_in',
        details=f'入住登记完成。健康状况: {"正常" if health_check_normal else "需关注"}, 物品交接: {"有" if items_list else "无"}'
    )
    
    db.session.commit()
    
    flash('入住登记完成！', 'success')
    return redirect(url_for('booking_detail', booking_id=booking_id))

@app.route('/booking/<int:booking_id>/check-out', methods=['GET', 'POST'])
@login_required
def check_out(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    
    if current_user.role != 'admin':
        flash('只有管理员可以执行离店结算', 'danger')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    if booking.status != 'checked_in':
        flash('只有已入住的预约可以离店', 'danger')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    if request.method == 'GET':
        return render_template('check_out.html', booking=booking, datetime=datetime)
    
    health_status = request.form.get('health_status', 'normal')
    health_notes = request.form.get('health_notes', '')
    items_returned = request.form.get('items_returned') == 'on'
    items_notes = request.form.get('items_notes', '')
    additional_charges = float(request.form.get('additional_charges', 0))
    additional_charges_notes = request.form.get('additional_charges_notes', '')
    owner_present = request.form.get('owner_present') == 'on'
    owner_signature = request.form.get('owner_signature') == 'on'
    notes = request.form.get('notes', '')
    
    check_out_time_str = request.form.get('check_out_time')
    if check_out_time_str:
        try:
            check_out_time = datetime.strptime(check_out_time_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            check_out_time = datetime.now()
    else:
        check_out_time = datetime.now()
    
    if not owner_signature:
        flash('请确认主人已确认离店信息', 'danger')
        return render_template('check_out.html', booking=booking, datetime=datetime)
    
    if not health_notes:
        flash('请填写健康检查备注', 'danger')
        return render_template('check_out.html', booking=booking, datetime=datetime)
    
    check_out_record = CheckOutRecord(
        booking_id=booking_id,
        admin_id=current_user.id,
        health_status=health_status,
        health_notes=health_notes,
        items_returned=items_returned,
        items_notes=items_notes,
        additional_charges=additional_charges,
        additional_charges_notes=additional_charges_notes,
        owner_present=owner_present,
        owner_signature=owner_signature,
        check_out_time=check_out_time,
        notes=notes
    )
    
    booking.status = 'completed'
    booking.actual_check_out = check_out_time
    
    if additional_charges > 0:
        pass
    
    db.session.add(check_out_record)
    
    log_operation(
        booking_id=booking_id,
        action='check_out',
        details=f'离店结算完成。健康状态: {health_status}, 额外费用: ¥{additional_charges}'
    )
    
    db.session.commit()
    
    flash('离店结算完成！', 'success')
    return redirect(url_for('booking_detail', booking_id=booking_id))

@app.route('/booking/<int:booking_id>/cancel', methods=['POST'])
@login_required
def cancel_booking(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    
    if current_user.id != booking.user_id and current_user.role != 'admin':
        flash('无权操作', 'danger')
        return redirect(url_for('bookings'))
    
    if booking.status not in ['pending', 'confirmed']:
        flash('该预约状态不允许取消', 'danger')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    booking.status = 'cancelled'
    db.session.commit()
    
    flash('预约已取消', 'info')
    return redirect(url_for('bookings'))

@app.route('/booking/<int:booking_id>/review', methods=['GET', 'POST'])
@login_required
def add_review(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    
    if current_user.id != booking.user_id:
        flash('只有预约用户可以评价', 'danger')
        return redirect(url_for('bookings'))
    
    if booking.status != 'completed':
        flash('只有已完成的预约可以评价', 'danger')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    existing_review = Review.query.filter_by(booking_id=booking_id).first()
    if existing_review:
        flash('您已经评价过了', 'info')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    if request.method == 'POST':
        rating = int(request.form.get('rating'))
        comment = request.form.get('comment')
        
        review = Review(
            booking_id=booking_id,
            location_id=booking.location_id,
            user_id=current_user.id,
            rating=rating,
            comment=comment
        )
        
        db.session.add(review)
        db.session.commit()
        
        flash('评价提交成功', 'success')
        return redirect(url_for('booking_detail', booking_id=booking_id))
    
    return render_template('add_review.html', booking=booking)

@app.route('/admin/locations', methods=['GET', 'POST'])
@login_required
def admin_locations():
    if current_user.role != 'admin':
        flash('需要管理员权限', 'danger')
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        name = request.form.get('name')
        address = request.form.get('address')
        description = request.form.get('description')
        price_per_day = float(request.form.get('price_per_day'))
        capacity = int(request.form.get('capacity'))
        available = request.form.get('available') == 'on'
        
        location = Location(
            name=name,
            address=address,
            description=description,
            price_per_day=price_per_day,
            capacity=capacity,
            available=available
        )
        
        db.session.add(location)
        db.session.commit()
        
        flash('寄养点位添加成功', 'success')
        return redirect(url_for('admin_locations'))
    
    locations = Location.query.all()
    return render_template('admin_locations.html', locations=locations)

@app.route('/admin/locations/<int:location_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_location(location_id):
    if current_user.role != 'admin':
        flash('需要管理员权限', 'danger')
        return redirect(url_for('index'))
    
    location = Location.query.get_or_404(location_id)
    
    if request.method == 'POST':
        location.name = request.form.get('name')
        location.address = request.form.get('address')
        location.description = request.form.get('description')
        location.price_per_day = float(request.form.get('price_per_day'))
        location.capacity = int(request.form.get('capacity'))
        location.available = request.form.get('available') == 'on'
        
        db.session.commit()
        flash('寄养点位更新成功', 'success')
        return redirect(url_for('admin_locations'))
    
    return render_template('edit_location.html', location=location)

@app.route('/admin/locations/<int:location_id>/delete', methods=['POST'])
@login_required
def delete_location(location_id):
    if current_user.role != 'admin':
        flash('需要管理员权限', 'danger')
        return redirect(url_for('index'))
    
    location = Location.query.get_or_404(location_id)
    db.session.delete(location)
    db.session.commit()
    
    flash('寄养点位删除成功', 'info')
    return redirect(url_for('admin_locations'))

@app.route('/dashboard')
@login_required
def dashboard():
    if current_user.role == 'admin':
        total_locations = Location.query.count()
        total_bookings = Booking.query.count()
        total_users = User.query.count()
        total_revenue = db.session.query(db.func.sum(Payment.amount)).filter_by(status='paid').scalar() or 0
        
        recent_bookings = Booking.query.order_by(Booking.created_at.desc()).limit(5).all()
        
        return render_template('admin_dashboard.html',
            total_locations=total_locations,
            total_bookings=total_bookings,
            total_users=total_users,
            total_revenue=total_revenue,
            recent_bookings=recent_bookings
        )
    else:
        user_pets = Pet.query.filter_by(owner_id=current_user.id).count()
        user_bookings = Booking.query.filter_by(user_id=current_user.id).count()
        user_payments = Payment.query.join(Booking).filter(Booking.user_id == current_user.id).count()
        
        recent_bookings = Booking.query.filter_by(user_id=current_user.id).order_by(Booking.created_at.desc()).limit(5).all()
        
        return render_template('user_dashboard.html',
            user_pets=user_pets,
            user_bookings=user_bookings,
            user_payments=user_payments,
            recent_bookings=recent_bookings
        )

@app.template_filter('datetimeformat')
def datetimeformat(value, format='%Y-%m-%d %H:%M'):
    if value is None:
        return ''
    if isinstance(value, date):
        value = datetime.combine(value, datetime.min.time())
    return value.strftime(format)

@app.template_filter('status_badge')
def status_badge(status):
    badges = {
        'pending': 'badge-warning',
        'confirmed': 'badge-info',
        'checked_in': 'badge-primary',
        'completed': 'badge-success',
        'cancelled': 'badge-secondary',
        'paid': 'badge-success',
        'refunded': 'badge-danger'
    }
    return badges.get(status, 'badge-secondary')

def create_admin():
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(
            username='admin',
            email='admin@example.com',
            password_hash=generate_password_hash('admin123'),
            phone='13800138000',
            role='admin'
        )
        db.session.add(admin)
        
        sample_locations = [
            Location(
                name='阳光宠物寄养中心',
                address='北京市朝阳区建国路88号',
                description='专业的宠物寄养服务，24小时专人照顾，提供舒适的寄养环境。',
                price_per_day=80.0,
                capacity=20,
                available=True
            ),
            Location(
                name='温馨宠物家园',
                address='上海市浦东新区张江高科技园区',
                description='家庭式寄养环境，让您的爱宠感受家的温暖。',
                price_per_day=60.0,
                capacity=10,
                available=True
            ),
            Location(
                name='豪华宠物酒店',
                address='广州市天河区珠江新城',
                description='五星级宠物酒店，豪华套房，专业营养师配餐。',
                price_per_day=150.0,
                capacity=15,
                available=True
            )
        ]
        
        for loc in sample_locations:
            db.session.add(loc)
        
        db.session.commit()
        print('Admin user created: admin/admin123')
        print('Sample locations created')

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        create_admin()
    app.run(debug=True, port=5000)
