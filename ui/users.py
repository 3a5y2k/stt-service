"""Create or update an account in the local, git-ignored users file."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('username')
p.add_argument('role', choices=('admin', 'user'))
a = p.parse_args()
username = a.username.lower()
if not re.fullmatch(r'[a-z0-9_.-]{1,64}', username):
    p.error('Ungültiger Benutzername')
password = getpass.getpass('Passwort (mindestens 16 Zeichen): ')
if len(password) < 16 or password != getpass.getpass('Wiederholen: '):
    p.error('Passwort zu kurz oder Bestätigung weicht ab')
os.umask(0o077)
path = Path(__file__).with_name('secrets') / 'users.json'
path.parent.mkdir(exist_ok=True)
users = json.loads(path.read_text()) if path.exists() else {}
salt = secrets.token_bytes(16)
users[username] = {'role': a.role, 'salt': salt.hex(),
                   'hash': hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()}
temp = path.with_suffix('.tmp')
temp.write_text(json.dumps(users, indent=2) + '\n')
temp.replace(path)
