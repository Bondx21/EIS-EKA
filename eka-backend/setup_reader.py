"""Generate one reader account entry locally; never invent employee accounts."""
import getpass
import json
import re
from admin_security import make_password_hash
from departments import DEPARTMENTS, normalize_departments


def main():
    username = input('Employee reader ID (3–80 letters, numbers, . _ @ -): ').strip()
    if not re.fullmatch(r'[A-Za-z0-9_.@-]{3,80}', username):
        raise SystemExit('Choose a valid reader ID.')
    print('Registered departments: ' + ', '.join(key for key, _ in DEPARTMENTS))
    try:
        ids = normalize_departments([value.strip() for value in input('Allowed department IDs (comma-separated): ').split(',')])
    except ValueError as error:
        raise SystemExit(str(error)) from error
    password = getpass.getpass('Reader password (12–256 characters): ')
    if not 12 <= len(password) <= 256:
        raise SystemExit('Use a password between 12 and 256 characters.')
    if password != getpass.getpass('Confirm password: '):
        raise SystemExit('Passwords did not match.')
    entry = {'username': username, 'password_hash': make_password_hash(password), 'department_ids': list(ids)}
    print('Add this entry to the server-only READER_ACCOUNTS_JSON array; preserve other existing entries:')
    print(json.dumps(entry))


if __name__ == '__main__':
    main()
