from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class SystemConfig(db.Model):
    __tablename__ = 'system_config'
    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.String(50))

class Dish(db.Model):
    __tablename__ = 'dishes'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    price = db.Column(db.Float, nullable=False)
    discount = db.Column(db.Float, default=1.0)
    category = db.Column(db.String(50), default="热菜")
    # 新增图片字段
    image = db.Column(db.String(100), nullable=True)

    def get_real_price(self):
        return round(self.price * self.discount, 2)

class Order(db.Model):
    __tablename__ = 'orders'
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(36), unique=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    status = db.Column(db.String(20), default='pending') 
    order_type = db.Column(db.String(20), nullable=False)
    phone = db.Column(db.String(20), nullable=False) 
    table_num = db.Column(db.String(20), nullable=True)
    room_fee = db.Column(db.Float, default=0.0)
    address = db.Column(db.String(200), nullable=True)
    delivery_time = db.Column(db.String(50), nullable=True)
    service_fee = db.Column(db.Float, default=0.0)
    total_amount = db.Column(db.Float, default=0.0)
    items = db.relationship('OrderItem', backref='order', lazy=True, cascade="all, delete-orphan")

class OrderItem(db.Model):
    __tablename__ = 'order_items'
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    dish_name = db.Column(db.String(100), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    price_at_order = db.Column(db.Float, nullable=False)
    
    @property
    def subtotal(self):
        return round(self.price_at_order * self.quantity, 2)