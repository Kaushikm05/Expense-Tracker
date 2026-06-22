from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_file
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from models import db, User, Category, Transaction, Budget
from datetime import datetime, date
import csv, io, os

app = Flask(__name__)
app.config['SECRET_KEY'] = 'expense-tracker-secret-2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///expense_tracker.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

PREDEFINED_CATEGORIES = [
    ('Food & Dining', 'expense'), ('Transportation', 'expense'), ('Shopping', 'expense'),
    ('Entertainment', 'expense'), ('Bills & Utilities', 'expense'), ('Healthcare', 'expense'),
    ('Education', 'expense'), ('Travel', 'expense'), ('Others', 'expense'),
    ('Salary', 'income'), ('Business', 'income'), ('Investments', 'income'), ('Other Income', 'income'),
]

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

def seed_categories():
    if not Category.query.filter_by(user_id=None).first():
        for name, ctype in PREDEFINED_CATEGORIES:
            db.session.add(Category(name=name, type=ctype, user_id=None))
        db.session.commit()

# ── Auth ──────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return redirect(url_for('dashboard') if current_user.is_authenticated else url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name'].strip()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return redirect(url_for('register'))
        user = User(name=name, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('Account created! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(request.form['password']):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('Invalid email or password.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# ── Dashboard ─────────────────────────────────────────────────────────────────

@app.route('/dashboard')
@login_required
def dashboard():
    today = date.today()
    month, year = today.month, today.year

    transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc()).all()
    monthly = [t for t in transactions if t.date.month == month and t.date.year == year]

    total_income = sum(t.amount for t in transactions if t.type == 'income')
    total_expense = sum(t.amount for t in transactions if t.type == 'expense')
    monthly_expense = sum(t.amount for t in monthly if t.type == 'expense')
    monthly_income = sum(t.amount for t in monthly if t.type == 'income')

    # Category spending for pie chart
    cat_spending = {}
    for t in monthly:
        if t.type == 'expense':
            cat_spending[t.category.name] = cat_spending.get(t.category.name, 0) + t.amount

    # Monthly trend (last 6 months)
    from collections import defaultdict
    monthly_trend = defaultdict(lambda: {'income': 0, 'expense': 0})
    for t in transactions:
        key = f"{t.date.year}-{t.date.month:02d}"
        monthly_trend[key][t.type] += t.amount
    trend_keys = sorted(monthly_trend.keys())[-6:]
    trend_data = {k: monthly_trend[k] for k in trend_keys}

    # Budget status
    budgets = Budget.query.filter_by(user_id=current_user.id, month=month, year=year).all()
    budget_status = []
    for b in budgets:
        spent = sum(t.amount for t in monthly if t.type == 'expense' and
                    (b.category_id is None or t.category_id == b.category_id))
        budget_status.append({
            'name': b.category.name if b.category_id else 'Overall',
            'limit': b.limit_amount,
            'spent': spent,
            'pct': min(round(spent / b.limit_amount * 100), 100) if b.limit_amount else 0
        })

    categories = Category.query.filter(
        (Category.user_id == None) | (Category.user_id == current_user.id)
    ).all()

    return render_template('dashboard.html',
        total_income=total_income, total_expense=total_expense,
        balance=total_income - total_expense,
        monthly_income=monthly_income, monthly_expense=monthly_expense,
        recent=transactions[:10], cat_spending=cat_spending,
        trend_data=trend_data, budget_status=budget_status,
        categories=categories, today=today,
        payment_methods=['Cash', 'Credit Card', 'Debit Card', 'UPI', 'Bank Transfer', 'Other']
    )

# ── Transactions ──────────────────────────────────────────────────────────────

@app.route('/transaction/add', methods=['POST'])
@login_required
def add_transaction():
    t = Transaction(
        user_id=current_user.id,
        category_id=int(request.form['category_id']),
        amount=float(request.form['amount']),
        date=datetime.strptime(request.form['date'], '%Y-%m-%d').date(),
        type=request.form['type'],
        notes=request.form.get('notes', ''),
        payment_method=request.form.get('payment_method', 'Cash'),
        is_recurring=bool(request.form.get('is_recurring'))
    )
    db.session.add(t)
    db.session.commit()
    flash('Transaction added.', 'success')
    return redirect(url_for('dashboard'))

@app.route('/transaction/edit/<int:tid>', methods=['POST'])
@login_required
def edit_transaction(tid):
    t = Transaction.query.filter_by(id=tid, user_id=current_user.id).first_or_404()
    t.category_id = int(request.form['category_id'])
    t.amount = float(request.form['amount'])
    t.date = datetime.strptime(request.form['date'], '%Y-%m-%d').date()
    t.type = request.form['type']
    t.notes = request.form.get('notes', '')
    t.payment_method = request.form.get('payment_method', 'Cash')
    db.session.commit()
    flash('Transaction updated.', 'success')
    return redirect(url_for('transactions'))

@app.route('/transaction/delete/<int:tid>', methods=['POST'])
@login_required
def delete_transaction(tid):
    t = Transaction.query.filter_by(id=tid, user_id=current_user.id).first_or_404()
    db.session.delete(t)
    db.session.commit()
    flash('Transaction deleted.', 'success')
    return redirect(request.referrer or url_for('transactions'))

@app.route('/transactions')
@login_required
def transactions():
    q = Transaction.query.filter_by(user_id=current_user.id)
    # Filters
    ttype = request.args.get('type')
    cat_id = request.args.get('category_id')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    payment = request.args.get('payment_method')

    if ttype: q = q.filter_by(type=ttype)
    if cat_id: q = q.filter_by(category_id=int(cat_id))
    if payment: q = q.filter_by(payment_method=payment)
    if date_from: q = q.filter(Transaction.date >= datetime.strptime(date_from, '%Y-%m-%d').date())
    if date_to: q = q.filter(Transaction.date <= datetime.strptime(date_to, '%Y-%m-%d').date())

    txns = q.order_by(Transaction.date.desc()).all()
    categories = Category.query.filter(
        (Category.user_id == None) | (Category.user_id == current_user.id)
    ).all()
    return render_template('transactions.html', transactions=txns, categories=categories,
        payment_methods=['Cash', 'Credit Card', 'Debit Card', 'UPI', 'Bank Transfer', 'Other'])

# ── Categories ────────────────────────────────────────────────────────────────

@app.route('/categories', methods=['GET', 'POST'])
@login_required
def categories():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'add':
            db.session.add(Category(name=request.form['name'], type=request.form['type'], user_id=current_user.id))
            db.session.commit()
            flash('Category added.', 'success')
        elif action == 'edit':
            cat = Category.query.filter_by(id=int(request.form['id']), user_id=current_user.id).first_or_404()
            cat.name = request.form['name']
            cat.type = request.form['type']
            db.session.commit()
            flash('Category updated.', 'success')
        elif action == 'delete':
            cat = Category.query.filter_by(id=int(request.form['id']), user_id=current_user.id).first_or_404()
            db.session.delete(cat)
            db.session.commit()
            flash('Category deleted.', 'success')
    cats = Category.query.filter(
        (Category.user_id == None) | (Category.user_id == current_user.id)
    ).all()
    return render_template('categories.html', categories=cats)

# ── Budgets ───────────────────────────────────────────────────────────────────

@app.route('/budgets', methods=['GET', 'POST'])
@login_required
def budgets():
    today = date.today()
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'add':
            cat_id = request.form.get('category_id') or None
            db.session.add(Budget(
                user_id=current_user.id,
                category_id=int(cat_id) if cat_id else None,
                limit_amount=float(request.form['limit_amount']),
                period=request.form['period'],
                month=int(request.form['month']),
                year=int(request.form['year'])
            ))
            db.session.commit()
            flash('Budget set.', 'success')
        elif action == 'delete':
            b = Budget.query.filter_by(id=int(request.form['id']), user_id=current_user.id).first_or_404()
            db.session.delete(b)
            db.session.commit()
            flash('Budget deleted.', 'success')

    all_budgets = Budget.query.filter_by(user_id=current_user.id).order_by(Budget.year.desc(), Budget.month.desc()).all()
    budget_data = []
    for b in all_budgets:
        spent = sum(t.amount for t in Transaction.query.filter_by(user_id=current_user.id, type='expense').all()
                    if t.date.month == b.month and t.date.year == b.year and
                    (b.category_id is None or t.category_id == b.category_id))
        budget_data.append({'budget': b, 'spent': spent,
                            'pct': min(round(spent / b.limit_amount * 100), 100) if b.limit_amount else 0})

    categories = Category.query.filter(
        (Category.user_id == None) | (Category.user_id == current_user.id)
    ).filter_by(type='expense').all()
    return render_template('budgets.html', budget_data=budget_data, categories=categories, today=today)

# ── Reports ───────────────────────────────────────────────────────────────────

@app.route('/reports')
@login_required
def reports():
    transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date).all()
    from collections import defaultdict
    monthly = defaultdict(lambda: {'income': 0, 'expense': 0})
    cat_totals = defaultdict(float)
    for t in transactions:
        key = f"{t.date.year}-{t.date.month:02d}"
        monthly[key][t.type] += t.amount
        if t.type == 'expense':
            cat_totals[t.category.name] += t.amount

    return render_template('reports.html', monthly=dict(monthly), cat_totals=dict(cat_totals))

# ── Export ────────────────────────────────────────────────────────────────────

@app.route('/export/csv')
@login_required
def export_csv():
    transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc()).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Date', 'Type', 'Category', 'Amount', 'Payment Method', 'Notes'])
    for t in transactions:
        writer.writerow([t.date, t.type, t.category.name, t.amount, t.payment_method, t.notes])
    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()),
                     mimetype='text/csv',
                     as_attachment=True,
                     download_name='transactions.csv')

# ── Profile ───────────────────────────────────────────────────────────────────

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'update':
            current_user.name = request.form['name']
            current_user.email = request.form['email']
            db.session.commit()
            flash('Profile updated.', 'success')
        elif action == 'password':
            if current_user.check_password(request.form['current_password']):
                current_user.set_password(request.form['new_password'])
                db.session.commit()
                flash('Password changed.', 'success')
            else:
                flash('Current password is incorrect.', 'danger')
    return render_template('profile.html')

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        seed_categories()
    app.run(debug=True)
