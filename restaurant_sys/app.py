from flask import Flask, render_template, request, redirect, url_for, session, flash
from models import db, Dish, Order, OrderItem, SystemConfig
# 引入安全文件名处理工具
from werkzeug.utils import secure_filename
import uuid
from datetime import datetime, date
import os
import atexit 

app = Flask(__name__)
app.secret_key = 'super_secret_key'

# === 路径配置 ===
basedir = os.path.abspath(os.path.dirname(__file__))
REPORT_DIR = os.path.join(basedir, 'data_reports')
DB_FILE = os.path.join(basedir, 'restaurant.db')

# 配置图片上传路径
UPLOAD_FOLDER = os.path.join(basedir, 'static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

# 自动创建所需文件夹
if not os.path.exists(REPORT_DIR): os.makedirs(REPORT_DIR)
if not os.path.exists(UPLOAD_FOLDER): os.makedirs(UPLOAD_FOLDER)

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + DB_FILE
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER # 注册上传路径配置

db.init_app(app)

# === 辅助函数：检查图片格式 ===
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# === 初始化数据库 ===
with app.app_context():
    db.create_all()
    if not Dish.query.first():
        seeds = [
            Dish(name="至尊红烧肉", price=48, category="热菜"),
            Dish(name="宫保鸡丁", price=32, discount=0.8, category="热菜"),
            Dish(name="清炒时蔬", price=18, category="素菜"),
            Dish(name="米饭", price=2, category="主食"),
            Dish(name="鲜榨橙汁", price=15, category="饮料"),
        ]
        db.session.add_all(seeds)
        db.session.commit()
    
    if not SystemConfig.query.filter_by(key='room_fee').first():
        db.session.add(SystemConfig(key='room_fee', value='20'))
        db.session.commit()

# === 辅助函数：获取包厢费 ===
def get_room_fee():
    cfg = SystemConfig.query.filter_by(key='room_fee').first()
    return float(cfg.value) if cfg else 0.0

# === 报表导出逻辑 ===
def generate_daily_report():
    with app.app_context():
        today_str = date.today().strftime('%Y-%m-%d')
        orders = Order.query.filter(Order.created_at.like(f'{today_str}%')).all()
        if not orders: return None
        stats = {'count': len(orders), 'total_sales': round(sum(o.total_amount for o in orders), 2)}
        html_content = render_template('report_template.html', orders=orders, date=today_str, stats=stats, generated_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        filename = os.path.join(REPORT_DIR, f'{today_str}.html')
        with open(filename, 'w', encoding='utf-8') as f: f.write(html_content)
        return filename
atexit.register(generate_daily_report)

# ================= 顾客端路由 =================

@app.route('/')
def index():
    # 获取所有菜品，并按分类排序（方便前端分组显示）
    dishes = Dish.query.order_by(Dish.category).all()
    return render_template('index.html', dishes=dishes)

@app.route('/my_orders', methods=['GET', 'POST'])
def customer_search():
    if request.method == 'POST':
        keyword = request.form.get('keyword')
        orders = Order.query.filter((Order.order_number == keyword) | (Order.phone == keyword)).order_by(Order.created_at.desc()).all()
        return render_template('customer_search.html', orders=orders, keyword=keyword)
    return render_template('customer_search.html')

@app.route('/order/<order_id>', methods=['GET', 'POST'])
def order_detail(order_id):
    order = Order.query.filter_by(order_number=order_id).first_or_404()
    if request.method == 'POST':
        if order.status == 'completed':
            flash("订单已完成，无法修改", "warning")
            return redirect(url_for('order_detail', order_id=order_id))
        dish_id = request.form.get('dish_id')
        qty = int(request.form.get('qty', 1))
        if qty > 0:
            dish = Dish.query.get(dish_id)
            if dish:
                real_price = dish.get_real_price()
                new_item = OrderItem(dish_name=dish.name, quantity=qty, price_at_order=real_price, order_id=order.id)
                db.session.add(new_item)
                order.total_amount += (real_price * qty)
                db.session.commit()
                flash(f"已成功添加 {dish.name} x{qty}", "success")
        return redirect(url_for('order_detail', order_id=order_id))
    all_dishes = Dish.query.all()
    return render_template('customer_order_detail.html', order=order, all_dishes=all_dishes)

@app.route('/checkout', methods=['POST'])
def checkout():
    cart_items = []
    total_dish_price = 0.0
    all_dishes = Dish.query.all()
    for dish in all_dishes:
        qty = int(request.form.get(f'qty_{dish.id}', 0))
        if qty > 0:
            real_price = dish.get_real_price()
            subtotal = real_price * qty
            total_dish_price += subtotal
            cart_items.append({'id': dish.id, 'name': dish.name, 'price': real_price, 'qty': qty, 'subtotal': subtotal})
    if not cart_items:
        flash("您还没有点菜哦！", "warning")
        return redirect(url_for('index'))
    return render_template('checkout.html', items=cart_items, base_total=total_dish_price, room_fee=get_room_fee())

@app.route('/place_order', methods=['POST'])
def place_order():
    order_type = request.form.get('order_type')
    phone = request.form.get('phone')
    new_order = Order(order_number=str(uuid.uuid4())[:8].upper(), order_type=order_type, created_at=datetime.now(), phone=phone, status='pending')
    
    base_price = float(request.form.get('base_price_hidden'))
    final_price = base_price
    if order_type == 'dine_in':
        new_order.table_num = request.form.get('table_num')
        room_fee = float(request.form.get('room_fee_hidden', 0))
        new_order.room_fee = room_fee
        final_price += room_fee
    else:
        new_order.address = request.form.get('address')
        new_order.delivery_time = request.form.get('delivery_time')
        service_fee = float(request.form.get('service_fee', 0))
        new_order.service_fee = service_fee
        final_price += service_fee
    new_order.total_amount = round(final_price, 2)
    
    dish_ids = request.form.getlist('dish_ids')
    for d_id in dish_ids:
        qty = int(request.form.get(f'final_qty_{d_id}'))
        price = float(request.form.get(f'final_price_{d_id}'))
        dish_name = request.form.get(f'final_name_{d_id}')
        item = OrderItem(dish_name=dish_name, quantity=qty, price_at_order=price)
        new_order.items.append(item)
    
    db.session.add(new_order)
    db.session.commit()
    return render_template('checkout.html', order_success=new_order)

# ================= 管理员端路由 =================

@app.route('/admin')
def admin_login():
    if session.get('is_admin'): return redirect(url_for('admin_dashboard'))
    return render_template('login.html')

@app.route('/admin/auth', methods=['POST'])
def admin_auth():
    if request.form.get('username') == 'admin' and request.form.get('password') == '123456':
        session['is_admin'] = True
        return redirect(url_for('admin_dashboard'))
    flash("账号密码错误", "danger")
    return redirect(url_for('admin_login'))

@app.route('/admin/logout')
def admin_logout():
    generate_daily_report()
    session.pop('is_admin', None)
    return redirect(url_for('index'))

@app.route('/admin/dashboard')
def admin_dashboard():
    if not session.get('is_admin'): return redirect(url_for('admin_login'))
    query_date = request.args.get('date', date.today().strftime('%Y-%m-%d'))
    search_key = request.args.get('search', '')
    query = Order.query.filter(Order.created_at.like(f'{query_date}%'))
    if search_key:
        query = query.filter((Order.order_number.contains(search_key)) | (Order.phone.contains(search_key)))
    orders = query.order_by(Order.created_at.desc()).all()
    return render_template('admin_dashboard.html', orders=orders, date=query_date)

@app.route('/admin/order/toggle_status/<int:oid>')
def toggle_order_status(oid):
    if not session.get('is_admin'): return redirect(url_for('admin_login'))
    order = Order.query.get(oid)
    if order:
        order.status = 'completed' if order.status == 'pending' else 'pending'
        db.session.commit()
        flash("订单状态已更新", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/order/delete/<int:oid>')
def delete_order(oid):
    if not session.get('is_admin'): return redirect(url_for('admin_login'))
    order = Order.query.get(oid)
    if order: db.session.delete(order); db.session.commit(); flash("订单已删除", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/settings', methods=['GET', 'POST'])
def admin_settings():
    if not session.get('is_admin'): return redirect(url_for('admin_login'))
    if request.method == 'POST':
        room_fee = request.form.get('room_fee')
        cfg = SystemConfig.query.filter_by(key='room_fee').first()
        if cfg: cfg.value = room_fee
        else: db.session.add(SystemConfig(key='room_fee', value=room_fee))
        db.session.commit()
        flash("设置已更新", "success")
    return render_template('admin_settings.html', room_fee=get_room_fee())

# === 修改后的菜单管理：支持图片上传 ===
@app.route('/admin/menu', methods=['GET', 'POST'])
def admin_menu():
    if not session.get('is_admin'): return redirect(url_for('admin_login'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        # 处理图片上传的内部函数
        def handle_image_upload(file):
            if file and allowed_file(file.filename):
                # 使用 uuid 重命名文件，防止重名和中文乱码
                filename = secure_filename(str(uuid.uuid4())[:8] + "_" + file.filename)
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                return filename
            return None

        if action == 'add':
            name = request.form.get('name')
            if Dish.query.filter_by(name=name).first():
                flash("菜品名称已存在", "warning")
            else:
                image_file = handle_image_upload(request.files.get('image'))
                new_dish = Dish(
                    name=name,
                    price=float(request.form.get('price')),
                    discount=float(request.form.get('discount')),
                    category=request.form.get('category'),
                    image=image_file # 保存文件名到数据库
                )
                db.session.add(new_dish)
                db.session.commit()
                flash("菜品添加成功", "success")
        
        elif action == 'edit':
            dish = Dish.query.get(request.form.get('dish_id'))
            if dish:
                dish.price = float(request.form.get('price'))
                dish.discount = float(request.form.get('discount'))
                # 如果上传了新图片，则替换；没上传则保持原样
                new_image = handle_image_upload(request.files.get('image'))
                if new_image:
                    dish.image = new_image
                db.session.commit()
        
        elif action == 'delete':
            dish = Dish.query.get(request.form.get('dish_id'))
            if dish: db.session.delete(dish); db.session.commit()
            
        return redirect(url_for('admin_menu'))
        
    dishes = Dish.query.all()
    return render_template('admin_menu.html', dishes=dishes)

@app.route('/admin/stats')
def admin_stats():
    if not session.get('is_admin'): return redirect(url_for('admin_login'))
    query_date = request.args.get('date', date.today().strftime('%Y-%m-%d'))
    orders = Order.query.filter(Order.created_at.like(f'{query_date}%')).all()
    stats = {'count': len(orders), 'total_sales': sum(o.total_amount for o in orders), 'dine_in_count': sum(1 for o in orders if o.order_type == 'dine_in'), 'takeout_count': sum(1 for o in orders if o.order_type == 'takeout'), 'dishes': {}}
    for o in orders:
        for item in o.items: stats['dishes'][item.dish_name] = stats['dishes'].get(item.dish_name, 0) + item.quantity
    stats['sorted_dishes'] = sorted(stats['dishes'].items(), key=lambda x: x[1], reverse=True)
    return render_template('admin_stats.html', stats=stats, date=query_date)

@app.route('/admin/export_report')
def manual_export_report():
    if not session.get('is_admin'): return redirect(url_for('admin_login'))
    filename = generate_daily_report()
    if filename: flash(f"报表生成成功: {os.path.basename(filename)}", "success")
    else: flash("今日无订单", "warning")
    return redirect(url_for('admin_dashboard'))

if __name__ == '__main__':
    # 0.0.0.0 表示允许外网访问，Replit 必须需要这个
    app.run(host='0.0.0.0', port=8080, debug=False)