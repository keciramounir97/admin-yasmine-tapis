from getpass import getpass
from backend.app import set_password
name=input('Admin username: ').strip() or 'admin'
password=getpass('Password (12 characters minimum): ')
if password!=getpass('Confirm password: '):raise SystemExit('Passwords do not match')
set_password(name,password)
print('Admin created. Start with: python -m uvicorn backend.app:app --host 127.0.0.1 --port 8001')
