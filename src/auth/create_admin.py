"""Create or reset an admin on this machine:  python -m src.auth.create_admin you@example.com"""
import getpass
import sys

from src.auth.service import create_admin

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m src.auth.create_admin <email>")
    pw = getpass.getpass("Password (8+ characters): ")
    if pw != getpass.getpass("Repeat: "):
        sys.exit("Passwords do not match.")
    print("Admin ready:", create_admin(sys.argv[1], pw)["id"])
