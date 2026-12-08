from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Tag, User

from .models import Feedback, MoodCheckIn
from .views import current_streak


class WellbeingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.stressed = Tag.objects.create(name="Stressed", kind=Tag.MOOD)
        cls.hopeful = Tag.objects.create(name="Hopeful", kind=Tag.MOOD)
        cls.gaming = Tag.objects.create(name="Gaming", kind=Tag.INTEREST)
        cls.alice = User.objects.create_user("alice", "alice@example.com", "pass12345!")
        cls.mod = User.objects.create_user("mod", "mod@example.com", "pass12345!", role=User.MODERATOR)

    # --- mood check-in ---
    def test_login_required(self):
        for name in ("wellbeing:mood", "wellbeing:feedback"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302)
            self.assertIn("/login/", r["Location"])

    def test_moderator_cannot_check_in(self):
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(reverse("wellbeing:mood")).status_code, 403)

    def test_checkin_saved_once_per_day_and_updates(self):
        self.client.force_login(self.alice)
        r = self.client.post(reverse("wellbeing:mood"), {"mood": self.stressed.pk, "note": " rough day "})
        self.assertRedirects(r, reverse("wellbeing:mood"))
        c = MoodCheckIn.objects.get()
        self.assertEqual((c.mood, c.note, c.date), (self.stressed, "rough day", timezone.localdate()))
        self.client.post(reverse("wellbeing:mood"), {"mood": self.hopeful.pk, "note": ""})
        self.assertEqual(MoodCheckIn.objects.count(), 1)  # updated, not duplicated
        self.assertEqual(MoodCheckIn.objects.get().mood, self.hopeful)

    def test_checkin_validation(self):
        self.client.force_login(self.alice)
        for data in [{}, {"mood": self.gaming.pk}, {"mood": 9999}, {"mood": self.stressed.pk, "note": "x" * 201}]:
            r = self.client.post(reverse("wellbeing:mood"), data)
            self.assertEqual(r.status_code, 200, data)
        self.assertEqual(MoodCheckIn.objects.count(), 0)

    def test_checkins_are_private_per_user(self):
        bob = User.objects.create_user("bob", "bob@example.com", "pass12345!")
        MoodCheckIn.objects.create(user=bob, mood=self.stressed, date=timezone.localdate(), note="bobs secret note")
        self.client.force_login(self.alice)
        self.assertNotContains(self.client.get(reverse("wellbeing:mood")), "bobs secret note")

    def test_streak(self):
        today = timezone.localdate()
        self.assertEqual(current_streak(self.alice, today), 0)
        for back in (0, 1, 2, 4):  # gap at day 3
            MoodCheckIn.objects.create(user=self.alice, mood=self.stressed, date=today - timedelta(days=back))
        self.assertEqual(current_streak(self.alice, today), 3)
        MoodCheckIn.objects.filter(date=today).delete()  # today not done yet: streak from yesterday
        self.assertEqual(current_streak(self.alice, today), 2)

    # --- resources ---
    def test_resources_public_and_lists_hotlines(self):
        r = self.client.get(reverse("wellbeing:resources"))  # logged out
        self.assertContains(r, "1553")
        self.assertContains(r, "911")

    # --- feedback ---
    def test_feedback_valid_and_invalid(self):
        self.client.force_login(self.alice)
        good = {"ease_of_use": 5, "helpfulness": 4, "felt_safe": 5, "would_recommend": "on", "comments": " nice "}
        r = self.client.post(reverse("wellbeing:feedback"), good)
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)
        f = Feedback.objects.get()
        self.assertEqual((f.user, f.ease_of_use, f.comments, f.would_recommend), (self.alice, 5, "nice", True))
        for bad in [{}, {**good, "ease_of_use": 6}, {**good, "felt_safe": 0}, {**good, "comments": "x" * 1001}]:
            self.assertEqual(self.client.post(reverse("wellbeing:feedback"), bad).status_code, 200)
        self.assertEqual(Feedback.objects.count(), 1)

    def test_moderator_dashboard_shows_feedback_stats(self):
        Feedback.objects.create(user=self.alice, ease_of_use=4, helpfulness=4, felt_safe=4)
        self.client.force_login(self.mod)
        self.assertContains(self.client.get(reverse("moderator_dashboard")), "1 response")
