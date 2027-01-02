import argparse 
import getpass
import sys
from contextlib import closing 
from werkzeug.security import generate_password_hash
from app import connect_database 

def set_password(username, password):
    if not isinstance(password, str) or not 8 <= len(password) <= 1024 or not password.isprintable():
        raise ValueError("Password must be 8 - 1024 characters.")

    password_hash = generate_password_hash(password)
    with closing(connect_database()) as connection, connection:
        result = connection.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (password_hash, username),
        )
        if result.rowcount == 0:
            return False
        connection.execute(
            "DELETE FROM sessions WHERE user_id = (SELECT user_id FROM users WHERE username = ?)",
            (username,),
        )
    return True

def main():
    parser = argparse.ArgumentParser(description="Set a fake lab user's password.")
    parser.add_argument("username")
    args = parser.parse_args()
    password = getpass.getpass("Choose a fake lab password: ")
    confirmation = getpass.getpass("Enter it again: ")
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    try:
        updated = set_password(args.username, password)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    if not updated:
        print("User not found.", file=sys.stderr)
        return 1
    print(f"Password set for {args.username}.")

    return 0

if __name__ == "__main__":
    sys.exit(main())
