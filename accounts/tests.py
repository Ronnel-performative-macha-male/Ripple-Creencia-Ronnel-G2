from django.test import TestCase
from django.urls import reverse

from .models import User

GOOD = "Str0ngPass!word"


def reg(**kw):
    data = {"username": "carol", "first_name": "Carol", "last_name": "D", "email": "carol@example.com",
            "password1": GOOD, "password2": GOOD}
    data.update(kw)
    return data


class RegistrationTests(TestCase):
    def test_valid_registration_creates_member_with_hashed_password(self):
        r = self.client.post(reverse("register"), reg())
        self.assertRedirects(r, reverse("login"))
        user = User.objects.get(username="carol")
        self.assertEqual(user.role, User.MEMBER)
        self.assertNotEqual(user.password, GOOD)

    def test_invalid_registrations_rejected(self):
        User.objects.create_user("taken", "taken@example.com", GOOD)
        bad = [reg(email="not-an-email"), reg(first_name=""), reg(password2="different"),
               reg(password1="12345678", password2="12345678"), reg(username="taken"),
               reg(email="TAKEN@example.com")]
        for data in bad:
            self.assertEqual(self.client.post(reverse("register"), data).status_code, 200, data)
        self.assertFalse(User.objects.filter(username="carol").exists())

    def test_cannot_register_as_moderator(self):
        self.client.post(reverse("register"), reg(role="moderator", is_staff="on", is_superuser="on"))
        user = User.objects.get(username="carol")
        self.assertEqual((user.role, user.is_staff, user.is_superuser), (User.MEMBER, False, False))


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("dave", "dave@example.com", GOOD)

    def test_login_ok_wrong_password_and_logout(self):
        bad = self.client.post(reverse("login"), {"username": "dave", "password": "nope"})
        self.assertEqual(bad.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        ok = self.client.post(reverse("login"), {"username": "dave", "password": GOOD})
        self.assertRedirects(ok, reverse("dashboard"), fetch_redirect_response=False)
        out = self.client.post(reverse("logout"))
        self.assertEqual(out.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)

    def test_logout_rejects_get(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)

    def test_login_does_not_redirect_to_other_sites(self):
        r = self.client.post(reverse("login") + "?next=https://evil.example/", {"username": "dave", "password": GOOD})
        self.assertNotIn("evil.example", r["Location"])


class DashboardAndProfileTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("erin", "erin@example.com", GOOD)
        self.other = User.objects.create_user("frank", "frank@example.com", GOOD)
        self.mod = User.objects.create_user("mo", "mo@example.com", GOOD, role=User.MODERATOR)

    def test_dashboards_require_login_and_correct_role(self):
        for name in ["dashboard", "member_dashboard", "moderator_dashboard", "profile", "edit_profile"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("moderator_dashboard")).status_code, 403)
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(reverse("member_dashboard")).status_code, 403)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("moderator_dashboard"))

    def test_profile_edit_only_changes_own_account_and_ignores_role(self):
        self.client.force_login(self.member)
        r = self.client.post(reverse("edit_profile"), {
            "first_name": "Erin", "last_name": "New", "email": "erin2@example.com", "bio": "hi",
            "role": "moderator", "username": "hacker", "id": self.other.pk})
        self.assertRedirects(r, reverse("profile"))
        self.member.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual((self.member.email, self.member.role, self.member.username), ("erin2@example.com", User.MEMBER, "erin"))
        self.assertEqual(self.other.email, "frank@example.com")

    def test_profile_edit_validation(self):
        self.client.force_login(self.member)
        base = {"first_name": "E", "last_name": "N", "email": "erin@example.com", "bio": ""}
        self.assertEqual(self.client.post(reverse("edit_profile"), {**base, "email": "frank@example.com"}).status_code, 200)
        self.assertEqual(self.client.post(reverse("edit_profile"), {**base, "bio": "x" * 301}).status_code, 200)
        self.assertEqual(self.client.post(reverse("edit_profile"), {**base, "first_name": ""}).status_code, 200)
