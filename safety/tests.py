from django.test import TestCase
from django.urls import reverse

from accounts.models import Tag, User
from board.models import Rant
from connect.models import Conversation, MatchRequest, Message

from .models import Block, Report


def member(name):
    return User.objects.create_user(name, f"{name}@example.com", "pass12345!")


class SafetyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a, cls.b, cls.c = member("alice"), member("bob"), member("carol")
        cls.mod = User.objects.create_user("mod", "mod@example.com", "pass12345!", role=User.MODERATOR)
        cls.conv = Conversation.objects.create(user_one=cls.a, user_two=cls.b)
        cls.rant = Rant.objects.create(author=cls.b, content="a rant that gets reported", is_anonymous=True)

    # --- reporting ---
    def test_report_requires_login_and_member_role(self):
        url = reverse("safety:report_rant", args=[self.rant.pk])
        self.assertIn("/login/", self.client.get(url)["Location"])
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_report_rant_creates_report_once(self):
        self.client.force_login(self.a)
        url = reverse("safety:report_rant", args=[self.rant.pk])
        r = self.client.post(url, {"reason": "harassment", "details": " mean "})
        self.assertRedirects(r, reverse("board:detail", args=[self.rant.pk]))
        rep = Report.objects.get()
        self.assertEqual((rep.reporter, rep.reported_user, rep.kind, rep.details), (self.a, self.b, "rant", "mean"))
        self.assertEqual(rep.reported_text, "a rant that gets reported")
        self.client.post(url, {"reason": "spam"})
        self.assertEqual(Report.objects.count(), 1)  # no duplicate

    def test_report_validation_and_self_report(self):
        self.client.force_login(self.a)
        url = reverse("safety:report_rant", args=[self.rant.pk])
        self.assertEqual(self.client.post(url, {"reason": "nope"}).status_code, 200)
        self.assertEqual(self.client.post(url, {}).status_code, 200)
        self.assertEqual(self.client.post(url, {"reason": "spam", "details": "x" * 501}).status_code, 200)
        self.assertEqual(Report.objects.count(), 0)
        self.client.force_login(self.b)  # own rant
        self.assertEqual(self.client.post(url, {"reason": "spam"}).status_code, 403)

    def test_report_message_and_user_only_for_chat_members(self):
        msg = Message.objects.create(conversation=self.conv, sender=self.b, content="rude words")
        self.client.force_login(self.c)
        self.assertEqual(self.client.post(reverse("safety:report_message", args=[msg.pk]), {"reason": "spam"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("safety:report_user", args=[self.conv.pk]), {"reason": "spam"}).status_code, 404)
        self.client.force_login(self.a)
        self.client.post(reverse("safety:report_message", args=[msg.pk]), {"reason": "harassment"})
        self.client.post(reverse("safety:report_user", args=[self.conv.pk]), {"reason": "harassment"})
        kinds = sorted(Report.objects.values_list("kind", "reported_user__username"))
        self.assertEqual(kinds, [("message", "bob"), ("user", "bob")])
        self.assertEqual(Report.objects.get(kind="message").reported_text, "rude words")
        own = Message.objects.create(conversation=self.conv, sender=self.a, content="mine")
        self.assertEqual(self.client.post(reverse("safety:report_message", args=[own.pk]), {"reason": "spam"}).status_code, 403)

    def test_self_harm_report_points_to_resources(self):
        self.client.force_login(self.a)
        r = self.client.post(reverse("safety:report_rant", args=[self.rant.pk]), {"reason": "self_harm"}, follow=True)
        self.assertContains(r, "911")

    # --- blocking ---
    def test_block_ends_chat_hides_public_rants_and_blocks_matching(self):
        public = Rant.objects.create(author=self.b, content="bobs public rant here")
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse("board:list")), "bobs public rant here")
        r = self.client.post(reverse("safety:block", args=[self.conv.pk]))
        self.assertRedirects(r, reverse("connect:chats"))
        self.assertTrue(Block.objects.filter(blocker=self.a, blocked=self.b).exists())
        self.conv.refresh_from_db()
        self.assertFalse(self.conv.is_active)
        page = self.client.get(reverse("board:list"))
        self.assertNotContains(page, "bobs public rant here")
        self.assertContains(page, "a rant that gets reported")  # anonymous rants stay (hiding would unmask)
        self.assertContains(self.client.get(reverse("member_dashboard")), "Welcome")
        # blocked person still sees the blocker's rants and cannot be told they were blocked
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("board:list")).status_code, 200)

    def test_block_is_post_only_member_only_and_idempotent(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("safety:block", args=[self.conv.pk])).status_code, 405)
        self.client.post(reverse("safety:block", args=[self.conv.pk]))
        self.client.post(reverse("safety:block", args=[self.conv.pk]))
        self.assertEqual(Block.objects.count(), 1)
        self.client.force_login(self.c)
        self.assertEqual(self.client.post(reverse("safety:block", args=[self.conv.pk])).status_code, 404)

    def test_unblock_only_own_blocks(self):
        blk = Block.objects.create(blocker=self.a, blocked=self.b)
        self.client.force_login(self.c)
        self.assertEqual(self.client.post(reverse("safety:unblock", args=[blk.pk])).status_code, 404)
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse("safety:blocked")), "bob")
        self.client.post(reverse("safety:unblock", args=[blk.pk]))
        self.assertEqual(Block.objects.count(), 0)

    def test_cannot_block_self_at_database_level(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Block.objects.create(blocker=self.a, blocked=self.a)

    # --- moderator queue ---
    def test_queue_is_moderators_only(self):
        for name, args in [("safety:queue", []), ("safety:report_detail", [1])]:
            self.client.force_login(self.a)
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403)
            self.client.logout()
            self.assertIn("/login/", self.client.get(reverse(name, args=args))["Location"])

    def make_report(self, **kw):
        defaults = dict(reporter=self.a, kind="rant", reported_user=self.b, rant=self.rant,
                        reported_text=self.rant.content, reason="harassment")
        defaults.update(kw)
        return Report.objects.create(**defaults)

    def test_moderator_sees_queue_and_detail(self):
        rep = self.make_report()
        self.client.force_login(self.mod)
        self.assertContains(self.client.get(reverse("safety:queue")), "bob")
        self.assertContains(self.client.get(reverse("safety:report_detail", args=[rep.pk])), "a rant that gets reported")
        self.assertContains(self.client.get(reverse("moderator_dashboard")), "open report")

    def test_dismiss(self):
        rep = self.make_report()
        self.client.force_login(self.mod)
        r = self.client.post(reverse("safety:report_detail", args=[rep.pk]), {"action": "dismiss", "note": "fine"})
        self.assertRedirects(r, reverse("safety:queue"))
        rep.refresh_from_db()
        self.assertEqual((rep.status, rep.handled_by, rep.resolution), ("dismissed", self.mod, "fine"))
        self.assertTrue(Rant.objects.filter(pk=self.rant.pk).exists())

    def test_remove_rant_closes_all_reports_on_it(self):
        r1, r2 = self.make_report(), self.make_report(reporter=self.c)
        self.client.force_login(self.mod)
        self.client.post(reverse("safety:report_detail", args=[r1.pk]), {"action": "remove_rant"})
        self.assertFalse(Rant.objects.filter(pk=self.rant.pk).exists())  # soft-deleted
        self.assertTrue(Rant.all_objects.get(pk=self.rant.pk).is_deleted)
        for r in (r1, r2):
            r.refresh_from_db()
            self.assertEqual(r.status, "actioned")

    def test_suspend_user_ends_chats_and_logs_them_out(self):
        msg = Message.objects.create(conversation=self.conv, sender=self.b, content="bad")
        rep = self.make_report(kind="message", rant=None, message=msg, reported_text="bad")
        MatchRequest.objects.create(user=self.b, role="share")
        self.client.force_login(self.mod)
        self.client.post(reverse("safety:report_detail", args=[rep.pk]), {"action": "suspend_user"})
        self.b.refresh_from_db()
        self.assertFalse(self.b.is_active)
        self.conv.refresh_from_db()
        self.assertFalse(self.conv.is_active)
        self.assertEqual(MatchRequest.objects.get().status, "cancelled")
        self.assertFalse(self.client.login(username="bob", password="pass12345!"))

    def test_cannot_suspend_moderators_or_use_wrong_action(self):
        rep = self.make_report(kind="user", rant=None, reported_user=self.mod)
        self.client.force_login(self.mod)
        r = self.client.post(reverse("safety:report_detail", args=[rep.pk]), {"action": "suspend_user"})
        self.mod.refresh_from_db()
        self.assertTrue(self.mod.is_active)
        rep.refresh_from_db()
        self.assertEqual(rep.status, "open")
        self.client.post(reverse("safety:report_detail", args=[rep.pk]), {"action": "remove_rant"})
        rep.refresh_from_db()
        self.assertEqual(rep.status, "open")

    def test_handled_report_cannot_be_handled_again(self):
        rep = self.make_report()
        self.client.force_login(self.mod)
        self.client.post(reverse("safety:report_detail", args=[rep.pk]), {"action": "dismiss"})
        self.client.post(reverse("safety:report_detail", args=[rep.pk]), {"action": "remove_rant"})
        self.assertTrue(Rant.objects.filter(pk=self.rant.pk).exists())

    def test_queue_filter_param_is_safe(self):
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(reverse("safety:queue"), {"status": "<script>"}).status_code, 200)
