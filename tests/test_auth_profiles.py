import os
import unittest

os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("SECRET_KEY", "unit-test-secret")
os.environ["ADMIN_EMAIL"] = "admin@example.test"
os.environ["ADMIN_PASSWORD"] = "test-admin-password"

from backend.app import Accounts, Details, app, db
from werkzeug.security import check_password_hash, generate_password_hash


class AuthenticationProfileTests(unittest.TestCase):
    def setUp(self):
        self.app_context = app.app_context()
        self.app_context.push()
        app.config["TESTING"] = True
        db.drop_all()
        db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.app_context.pop()

    def test_test_database_is_in_memory(self):
        self.assertIsNone(db.engine.url.database)

    def create_account(self, role="Tenant", email=None):
        account = Accounts(
            name="Example User",
            email=email or f"{role.lower()}@example.test",
            password=generate_password_hash("old-password"),
            role=role,
        )
        db.session.add(account)
        db.session.commit()
        return account

    def sign_in_as(self, account):
        with self.client.session_transaction() as browser_session:
            browser_session["account_id"] = account.sno

    def test_registration_cannot_choose_privileged_role(self):
        response = self.client.post(
            "/register",
            data={
                "name": "New Landlord",
                "email": "new@example.test",
                "passw": "password123",
                "re_password": "password123",
                "role": "Admin",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Accounts.query.filter_by(email="new@example.test").one().role, "Landlord")

    def test_tenant_login_cannot_authenticate_as_landlord(self):
        tenant = self.create_account()

        response = self.client.post(
            "/login",
            data={"email": tenant.email, "passw": "old-password"},
        )

        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("account_id", browser_session)

        tenant_login = self.client.post(
            "/userlogin",
            data={"email": tenant.email, "passw": "old-password"},
        )
        self.assertEqual(tenant_login.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertEqual(browser_session["account_id"], tenant.sno)
            self.assertTrue(browser_session.permanent)
        category_page = self.client.get("/newoffer2")
        self.assertIn(b"My account", category_page.data)
        with self.client.session_transaction() as browser_session:
            browser_session["role"] = "Landlord"
        response = self.client.get("/landlord")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/account")

    def test_persistent_login_expires_and_logout_clears_session(self):
        landlord = self.create_account(role="Landlord")

        response = self.client.post(
            "/login",
            data={"email": landlord.email, "passw": "old-password"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("Expires=", response.headers["Set-Cookie"])
        with self.client.session_transaction() as browser_session:
            self.assertEqual(browser_session["account_id"], landlord.sno)
            self.assertTrue(browser_session.permanent)

        self.assertEqual(self.client.get("/account").status_code, 200)
        logout_response = self.client.get("/logout")
        self.assertEqual(logout_response.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("account_id", browser_session)
            self.assertFalse(browser_session.permanent)
        self.assertEqual(self.client.get("/account").headers["Location"], "/login")

    def test_signed_in_navigation_has_profile_menu_actions(self):
        account = self.create_account()
        self.sign_in_as(account)

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"profile-icon", response.data)
        self.assertIn(b"Example User", response.data)
        self.assertIn(b"Tenant", response.data)
        self.assertIn(b"My account", response.data)
        self.assertIn(b"Edit profile", response.data)
        self.assertIn(b"Sign out", response.data)

    def test_account_dashboard_content_matches_account_role(self):
        tenant = self.create_account()
        self.sign_in_as(tenant)
        tenant_page = self.client.get("/account")
        self.assertEqual(tenant_page.status_code, 200)
        self.assertIn(b"Find your next property", tenant_page.data)
        self.assertIn(b"Browse categories", tenant_page.data)
        self.assertNotIn(b"Add a listing", tenant_page.data)

        landlord = self.create_account(role="Landlord", email="landlord@example.test")
        self.sign_in_as(landlord)
        landlord_page = self.client.get("/account")
        self.assertEqual(landlord_page.status_code, 200)
        self.assertIn(b"Property management", landlord_page.data)
        self.assertIn(b"Add a listing", landlord_page.data)

    def test_tenant_does_not_see_landlord_actions(self):
        tenant = self.create_account()
        self.sign_in_as(tenant)

        for path in ("/", "/index2"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(b"List your land", response.data)

        landlord = self.create_account(role="Landlord", email="landlord@example.test")
        self.sign_in_as(landlord)
        response = self.client.get("/")
        self.assertIn(b"List your land", response.data)

    def test_landlord_cannot_delete_another_landlords_listing(self):
        owner = self.create_account(role="Landlord", email="owner@example.test")
        other_landlord = self.create_account(role="Landlord", email="other@example.test")
        listing = Details(
            name="Owner farm",
            location="Example location",
            contact_no="0000000000",
            owner_id=owner.sno,
        )
        db.session.add(listing)
        db.session.commit()
        listing_id = listing.sno
        self.sign_in_as(other_landlord)

        response = self.client.post(f"/properties/{listing_id}/delete")

        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(db.session.get(Details, listing_id))

    def test_profile_update_requires_current_password_and_hashes_new_password(self):
        account = self.create_account(role="Landlord")
        self.sign_in_as(account)

        unauthorized = self.client.post(
            "/profile",
            data={
                "name": "Changed Name",
                "email": "changed@example.test",
                "current_password": "wrong-password",
            },
        )
        self.assertEqual(unauthorized.status_code, 200)
        db.session.refresh(account)
        self.assertEqual(account.email, "landlord@example.test")

        updated = self.client.post(
            "/profile",
            data={
                "name": "Changed Name",
                "email": "changed@example.test",
                "current_password": "old-password",
                "new_password": "new-password",
                "confirm_password": "new-password",
            },
        )
        self.assertEqual(updated.status_code, 302)
        self.assertEqual(updated.headers["Location"], "/login")
        db.session.refresh(account)
        self.assertEqual(account.name, "Changed Name")
        self.assertTrue(check_password_hash(account.password, "new-password"))
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("account_id", browser_session)

        login = self.client.post(
            "/login",
            data={"email": account.email, "passw": "new-password"},
        )
        self.assertEqual(login.status_code, 302)
        self.assertEqual(login.headers["Location"], "/account")

    def test_deleted_account_session_cannot_access_profile(self):
        account = self.create_account()
        self.sign_in_as(account)
        db.session.delete(account)
        db.session.commit()

        response = self.client.get("/profile")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")

    def test_admin_dashboard_requires_valid_environment_credentials(self):
        invalid = self.client.post(
            "/dashboard",
            data={"email": "admin@example.test", "passw": "wrong"},
        )
        self.assertEqual(invalid.status_code, 302)
        self.assertEqual(invalid.headers["Location"], "/dashboard")

        valid = self.client.post(
            "/dashboard",
            data={"email": "admin@example.test", "passw": "test-admin-password"},
        )
        self.assertEqual(valid.status_code, 200)
        self.assertIn(b"Admin dashboard", valid.data)


if __name__ == "__main__":
    unittest.main()
