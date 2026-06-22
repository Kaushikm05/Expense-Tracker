import sys
from app import app, db
from models import User
from werkzeug.security import generate_password_hash

with app.app_context():
    db.create_all()

    # create a test user if not exists
    if not User.query.filter_by(email='test@bms.com').first():
        u = User(name='Test User', email='test@bms.com', password_hash=generate_password_hash('test123'), role='admin')
        db.session.add(u)
        db.session.commit()

    with app.test_client() as c:
        # test public pages
        for path in ['/login', '/register']:
            try:
                r = c.get(path)
                print(f'GET {path}: {r.status_code}')
                if r.status_code != 200:
                    print('  BODY:', r.data[:300].decode())
            except Exception as e:
                print(f'GET {path} ERROR: {e}')

        # login
        r = c.post('/login', data={'email': 'test@bms.com', 'password': 'test123'}, follow_redirects=True)
        print(f'POST /login: {r.status_code}')

        # test authenticated pages
        for path in ['/dashboard', '/transactions', '/categories', '/budgets', '/reports', '/profile']:
            try:
                r = c.get(path, follow_redirects=True)
                print(f'GET {path}: {r.status_code}')
                if r.status_code != 200:
                    print('  BODY:', r.data[:300].decode())
            except Exception as e:
                print(f'GET {path} ERROR: {e}')

print('Done.')
