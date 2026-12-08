from unittest import mock

from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import Tag, User

from .models import Rant, Reaction


class BoardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.mood = Tag.objects.create(name="Stressed", kind=Tag.MOOD)
        cls.interest = Tag.objects.create(name="Gaming", kind=Tag.INTEREST)
        cls.alice = User.objects.create_user("alice", "alice@example.com", "pass12345!")
        cls.bob = User.objects.create_user("bob", "bob@example.com", "pass12345!")
        cls.mod = User.objects.create_user(
            "mod", "mod@example.com", "pass12345!", role=User.MODERATOR
        )

    def post_rant(self, **kw):
        data = {"title": "", "mood": self.mood.pk, "content": "This week was really rough."}
        data.update(kw)
        return self.client.post(reverse("board:create"), data)

    # --- access ---
    def test_logged_out_redirected_to_login(self):
        for name, args in [("board:list", []), ("board:create", []), ("board:mine", []),
                           ("board:detail", [1]), ("board:edit", [1]), ("board:delete", [1])]:
            r = self.client.get(reverse(name, args=args))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/login/", r["Location"])

    # --- create + validation ---
    def test_create_saves_with_author(self):
        self.client.force_login(self.alice)
        r = self.post_rant(is_anonymous="on")
        rant = Rant.objects.get()
        self.assertRedirects(r, reverse("board:detail", args=[rant.pk]))
        self.assertEqual(rant.author, self.alice)
        self.assertTrue(rant.is_anonymous)

    def test_too_short_and_blank_rejected(self):
        self.client.force_login(self.alice)
        for text in ["short", "          ", ""]:
            r = self.post_rant(content=text)
            self.assertEqual(r.status_code, 200)
        self.assertEqual(Rant.objects.count(), 0)

    def test_too_long_rejected(self):
        self.client.force_login(self.alice)
        self.post_rant(content="x" * 1001)
        self.assertEqual(Rant.objects.count(), 0)

    def test_interest_tag_not_allowed_as_mood(self):
        self.client.force_login(self.alice)
        self.post_rant(mood=self.interest.pk)
        self.assertEqual(Rant.objects.count(), 0)

    def test_daily_limit(self):
        self.client.force_login(self.alice)
        for i in range(10):
            self.post_rant(content=f"Rant number {i} for today.")
        r = self.post_rant(content="One rant too many today.")
        self.assertEqual(Rant.objects.count(), 10)
        self.assertContains(r, "up to 10 rants per day")

    # --- anonymity ---
    def test_anonymous_hidden_from_members_visible_to_moderator(self):
        Rant.objects.create(author=self.alice, content="a secret rant here", is_anonymous=True)
        self.client.force_login(self.bob)
        page = self.client.get(reverse("board:list"))
        self.assertContains(page, "Anonymous")
        self.assertNotContains(page, "alice")
        self.client.force_login(self.mod)
        page = self.client.get(reverse("board:list"))
        self.assertContains(page, "posted by alice")

    # --- update / delete permissions ---
    def test_only_author_can_edit(self):
        rant = Rant.objects.create(author=self.alice, content="original content here")
        url = reverse("board:edit", args=[rant.pk])
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"content": "hacked content here"}).status_code, 403)
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.alice)
        r = self.client.post(url, {"title": "", "content": "updated content here"})
        self.assertEqual(r.status_code, 302)
        rant.refresh_from_db()
        self.assertEqual(rant.content, "updated content here")

    def test_delete_permissions(self):
        rant = Rant.objects.create(author=self.alice, content="to be deleted maybe")
        url = reverse("board:delete", args=[rant.pk])
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(Rant.objects.count(), 1)
        self.client.force_login(self.mod)  # moderators may delete any rant
        self.client.post(url)
        self.assertEqual(Rant.objects.count(), 0)

    def test_author_can_delete_own(self):
        rant = Rant.objects.create(author=self.alice, content="to be deleted maybe")
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse("board:delete", args=[rant.pk])).status_code, 200)
        self.client.post(reverse("board:delete", args=[rant.pk]))
        self.assertEqual(Rant.objects.count(), 0)

    # --- dashboards / integration ---
    def test_dashboards_show_feature(self):
        Rant.objects.create(author=self.alice, content="dashboard visible rant")
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(reverse("member_dashboard")), "dashboard visible rant")
        self.client.force_login(self.mod)
        self.assertContains(self.client.get(reverse("moderator_dashboard")), "Total rants")

    def test_role_dashboards_still_protected(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse("moderator_dashboard")).status_code, 403)
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(reverse("member_dashboard")).status_code, 403)

    def test_profile_lists_past_posts(self):
        Rant.objects.create(author=self.alice, content="my own past post here")
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(reverse("profile")), "my own past post here")

    def test_register_login_standard_features(self):
        r = self.client.post(reverse("register"), {
            "username": "carol", "first_name": "C", "last_name": "D",
            "email": "carol@example.com", "password1": "Str0ngPass!word", "password2": "Str0ngPass!word"})
        self.assertRedirects(r, reverse("login"))
        self.assertNotEqual(User.objects.get(username="carol").password, "Str0ngPass!word")
        dup = self.client.post(reverse("register"), {
            "username": "carol2", "first_name": "C", "last_name": "D",
            "email": "CAROL@example.com", "password1": "Str0ngPass!word", "password2": "Str0ngPass!word"})
        self.assertContains(dup, "already exists")


class HardeningBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.mood = Tag.objects.create(name="Stressed", kind=Tag.MOOD)
        cls.interest = Tag.objects.create(name="Gaming", kind=Tag.INTEREST)
        cls.alice = User.objects.create_user("alice", "alice@example.com", "pass12345!")
        cls.bob = User.objects.create_user("bob", "bob@example.com", "pass12345!")
        cls.mod = User.objects.create_user("mod", "mod@example.com", "pass12345!", role=User.MODERATOR)


class ValidationTests(HardeningBase):
    """Server-side validation and business rules (bypasses HTML 'required')."""

    def post(self, **kw):
        data = {"title": "", "mood": "", "content": "A perfectly valid rant."}
        data.update(kw)
        return self.client.post(reverse("board:create"), data)

    def test_valid_rant_saved_then_redirect_with_success_message(self):
        self.client.force_login(self.alice)
        r = self.post(title="  Hello  ", mood=self.mood.pk, content="  Valid content here.  ")
        rant = Rant.objects.get()
        self.assertRedirects(r, reverse("board:detail", args=[rant.pk]), fetch_redirect_response=False)
        self.assertEqual((rant.title, rant.content), ("Hello", "Valid content here."))
        self.assertContains(self.client.get(r["Location"]), "Your rant has been posted.")

    def test_invalid_input_shows_error_and_saves_nothing(self):
        self.client.force_login(self.alice)
        r = self.post(content="short")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "at least 10 characters")
        self.assertEqual(Rant.objects.count(), 0)

    def test_title_longer_than_100_rejected(self):
        self.client.force_login(self.alice)
        self.post(title="t" * 101)
        self.assertEqual(Rant.objects.count(), 0)

    def test_invalid_mood_id_rejected(self):
        self.client.force_login(self.alice)
        for bad in ["99999", "abc", "-1"]:
            self.post(mood=bad)
        self.assertEqual(Rant.objects.count(), 0)

    def test_duplicate_submission_blocked(self):
        self.client.force_login(self.alice)
        self.post(content="Exactly the same text.")
        r = self.post(content="Exactly the same text.")
        self.assertContains(r, "already posted this rant")
        self.assertEqual(Rant.objects.count(), 1)

    def test_edit_invalid_does_not_change_rant(self):
        rant = Rant.objects.create(author=self.alice, content="original content here")
        self.client.force_login(self.alice)
        r = self.client.post(reverse("board:edit", args=[rant.pk]), {"content": "tiny"})
        self.assertEqual(r.status_code, 200)
        rant.refresh_from_db()
        self.assertEqual(rant.content, "original content here")

    def test_database_constraint_rejects_short_content(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Rant.objects.create(author=self.alice, content="short")

    def test_weird_mood_filter_values_do_not_crash(self):
        self.client.force_login(self.alice)
        for bad in ["\u00b2", "9" * 60, "-5", "1.5", "abc", "%00", ""]:
            r = self.client.get(reverse("board:list"), {"mood": bad})
            self.assertEqual(r.status_code, 200, bad)
        self.assertEqual(self.client.get(reverse("board:list"), {"page": "zzz"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("board:list"), {"page": "9999"}).status_code, 200)


class AccessControlTests(HardeningBase):
    def setUp(self):
        self.rant = Rant.objects.create(author=self.alice, content="alice private thoughts")

    def test_login_required_on_every_view_including_react(self):
        for name in ["list", "mine", "create", "detail", "edit", "delete", "react"]:
            args = [self.rant.pk] if name in ("detail", "edit", "delete", "react") else []
            r = self.client.get(reverse("board:" + name, args=args))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/login/", r["Location"], name)
        post = self.client.post(reverse("board:react", args=[self.rant.pk]), {"kind": "heart"})
        self.assertEqual(post.status_code, 302)
        self.assertEqual(Reaction.objects.count(), 0)

    def test_other_user_cannot_edit_or_delete_by_changing_id(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse("board:edit", args=[self.rant.pk]), {"content": "hacked content!!"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("board:delete", args=[self.rant.pk])).status_code, 403)
        self.rant.refresh_from_db()
        self.assertEqual(self.rant.content, "alice private thoughts")
        self.assertFalse(self.rant.is_deleted)

    def test_my_rants_only_lists_own(self):
        Rant.objects.create(author=self.bob, content="bob's own rant text")
        self.client.force_login(self.alice)
        page = self.client.get(reverse("board:mine"))
        self.assertContains(page, "alice private thoughts")
        self.assertNotContains(page, "bob's own rant text")

    def test_anonymous_author_not_leaked_anywhere_to_members(self):
        self.rant.delete()  # leave only the anonymous rant on the board
        anon = Rant.objects.create(author=self.alice, content="secret anonymous rant", is_anonymous=True)
        self.client.force_login(self.bob)
        for url in [reverse("board:detail", args=[anon.pk]), reverse("board:list"), reverse("member_dashboard")]:
            self.assertNotContains(self.client.get(url), "alice", msg_prefix=url)

    def test_delete_and_react_reject_get_and_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.alice)
        r = client.post(reverse("board:delete", args=[self.rant.pk]))
        self.assertEqual(r.status_code, 403)  # no CSRF token -> blocked
        self.assertContains(r, "form has expired", status_code=403)
        self.rant.refresh_from_db()
        self.assertFalse(self.rant.is_deleted)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("board:react", args=[self.rant.pk])).status_code, 405)

    def test_moderator_cannot_edit_or_react(self):
        self.client.force_login(self.mod)
        self.assertEqual(self.client.post(reverse("board:edit", args=[self.rant.pk]), {"content": "mod edit attempt"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("board:react", args=[self.rant.pk]), {"kind": "heart"}).status_code, 403)


class ReactionTests(HardeningBase):
    def setUp(self):
        self.rant = Rant.objects.create(author=self.alice, content="please be kind to me")
        self.url = reverse("board:react", args=[self.rant.pk])

    def test_react_change_and_remove(self):
        self.client.force_login(self.bob)
        self.client.post(self.url, {"kind": "heart"})
        self.assertEqual(Reaction.objects.get().kind, "heart")
        self.client.post(self.url, {"kind": "hug"})
        self.assertEqual(Reaction.objects.get().kind, "hug")
        self.client.post(self.url, {"kind": "hug"})
        self.assertEqual(Reaction.objects.count(), 0)

    def test_invalid_kind_and_own_rant_rejected(self):
        self.client.force_login(self.bob)
        self.client.post(self.url, {"kind": "<script>"})
        self.assertEqual(Reaction.objects.count(), 0)
        self.client.force_login(self.alice)
        self.client.post(self.url, {"kind": "heart"})
        self.assertEqual(Reaction.objects.count(), 0)

    def test_one_reaction_per_user_enforced_by_database(self):
        Reaction.objects.create(rant=self.rant, user=self.bob, kind="heart")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Reaction.objects.create(rant=self.rant, user=self.bob, kind="hug")

    def test_totals_private_to_author_and_moderator(self):
        Reaction.objects.create(rant=self.rant, user=self.bob, kind="heart")
        self.client.force_login(self.bob)
        self.assertNotContains(self.client.get(reverse("board:detail", args=[self.rant.pk])), "Support received")
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(reverse("board:detail", args=[self.rant.pk])), "Support received: 1")
        self.client.force_login(self.mod)
        self.assertContains(self.client.get(reverse("board:detail", args=[self.rant.pk])), "Support received: 1")

    def test_open_redirect_blocked(self):
        self.client.force_login(self.bob)
        r = self.client.post(self.url, {"kind": "heart", "next": "https://evil.example/x"})
        self.assertEqual(r["Location"], reverse("board:detail", args=[self.rant.pk]))


class SoftDeleteTests(HardeningBase):
    def test_deleted_rant_hidden_everywhere_but_kept_in_database(self):
        rant = Rant.objects.create(author=self.alice, content="delete me softly")
        Reaction.objects.create(rant=rant, user=self.bob, kind="heart")
        self.client.force_login(self.alice)
        r = self.client.post(reverse("board:delete", args=[rant.pk]))
        self.assertRedirects(r, reverse("board:list"))
        self.assertEqual(Rant.objects.count(), 0)
        self.assertEqual(Rant.all_objects.count(), 1)
        self.assertEqual(Rant.all_objects.get().deleted_by, self.alice)
        self.assertEqual(Reaction.objects.count(), 1)
        self.assertEqual(self.client.get(reverse("board:detail", args=[rant.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("board:edit", args=[rant.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("board:list")), "delete me softly")

    def test_deleting_does_not_reset_daily_limit(self):
        self.client.force_login(self.alice)
        for i in range(10):
            r = self.client.post(reverse("board:create"), {"content": f"Daily limited rant {i}."})
            rant = Rant.objects.latest("id")
            self.client.post(reverse("board:delete", args=[rant.pk]))
        r = self.client.post(reverse("board:create"), {"content": "The eleventh rant today."})
        self.assertContains(r, "up to 10 rants per day")

    def test_delete_confirmation_page_does_not_delete(self):
        rant = Rant.objects.create(author=self.alice, content="still here after get")
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse("board:delete", args=[rant.pk])).status_code, 200)
        self.assertEqual(Rant.objects.count(), 1)


class ErrorPageTests(HardeningBase):
    def test_unknown_ids_and_urls_give_custom_404(self):
        self.client.force_login(self.alice)
        for url in [reverse("board:detail", args=[99999]), reverse("board:edit", args=[99999]),
                    reverse("board:delete", args=[99999]), "/no/such/page/",
                    "/board/99999999999999999999999/"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 404, url)
            self.assertContains(r, "Page not found", status_code=404)
        self.assertEqual(self.client.post(reverse("board:react", args=[99999]), {"kind": "heart"}).status_code, 404)

    def test_server_error_shows_custom_500_without_traceback(self):
        self.client.force_login(self.alice)
        client = Client(raise_request_exception=False)
        client.force_login(self.alice)
        with mock.patch("board.views.Paginator", side_effect=RuntimeError("boom secret detail")):
            r = client.get(reverse("board:list"))
        self.assertEqual(r.status_code, 500)
        self.assertContains(r, "Something went wrong", status_code=500)
        self.assertNotContains(r, "boom secret detail", status_code=500)
        self.assertNotContains(r, "Traceback", status_code=500)


class QueryCountTests(HardeningBase):
    def test_board_page_query_count_does_not_grow_with_rants(self):
        for i in range(8):
            Rant.objects.create(author=self.alice, mood=self.mood, content=f"rant number {i} here")
        self.client.force_login(self.bob)
        self.client.get(reverse("board:list"))  # warm up (session, etc.)
        with self.assertNumQueries(7):
            self.client.get(reverse("board:list"))
        for i in range(8, 16):
            Rant.objects.create(author=self.alice, mood=self.mood, content=f"rant number {i} here")
        with self.assertNumQueries(7):  # same number with twice as many rants
            self.client.get(reverse("board:list"))
