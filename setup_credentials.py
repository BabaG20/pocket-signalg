"""One-time local setup for PocketSignalG credentials."""
from getpass import getpass
from credential_store import save_credentials, load_credentials

def main():
    print("PocketSignalG secure Pocket Option login setup")
    print("Credentials are saved in Windows Credential Manager, not in .env or GitHub.")
    existing = load_credentials()
    if existing:
        answer = input("Credentials already exist. Replace them? [y/N]: ").strip().lower()
        if answer != "y":
            print("No changes made.")
            return
    email = input("Pocket Option email: ").strip()
    password = getpass("Pocket Option password (hidden): ")
    confirm = getpass("Confirm password (hidden): ")
    if password != confirm:
        print("Passwords did not match. Nothing was saved.")
        return
    save_credentials(email, password)
    print("Saved securely in Windows Credential Manager.")
    print("You can now restart PocketSignalG. If Pocket Option requests CAPTCHA/2FA, complete it manually.")

if __name__ == "__main__":
    main()
