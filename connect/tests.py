from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Tag, User
from safety.models import Block

from .models import Conversation, MatchRequest, Message
from .services import request_match


def member(name):
    return User.objects.create_user(name, f"{name}@example.com", "pass12345!")


class MatchingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = Tag.objects.create(name="School", kind=Tag.INTEREST)
        cls.family = Tag.objects.create(name="Family", kind=Tag.INTEREST)
        cls.a, cls.b, cls.c = member("a"), member("b"), member("c")

    def test_first_request_waits_second_complementary_request_matches(self):
        req, conv = request_match(self.a, MatchRequest.SHARE)
        self.assertIsNone(conv)
        self.assertEqual(req.status, MatchRequest.WAITING)
        req_b, conv = request_match(self.b, MatchRequest.LISTEN)
        self.assertIsNotNone(conv)
        self.assertEqual({conv.user_one, conv.user_two}, {self.a, self.b})
        self.assertEqual(MatchRequest.objects.filter(status=MatchRequest.MATCHED).count(), 2)

    def test_same_role_does_not_match(self):
        request_match(self.a, MatchRequest.SHARE)
        _, conv = request_match(self.b, MatchRequest.SHARE)
        self.assertIsNone(conv)

    def test_cannot_have_two_waiting_requests(self):
        request_match(self.a, MatchRequest.SHARE)
        with self.assertRaises(ValueError):
            request_match(self.a, MatchRequest.LISTEN)

    def test_tags_must_be_compatible_and_same_tag_preferred(self):
        request_match(self.a, MatchRequest.SHARE, self.school)
        _, conv = request_match(self.b, MatchRequest.LISTEN, self.family)  # different topic
        self.assertIsNone(conv)
        # c has no preference: matches the oldest waiting sharer (a, School)
        _, conv = request_match(self.c, MatchRequest.LISTEN)
        self.assertEqual(conv.user_one, self.a)

    def test_same_tag_preferred_over_older_untagged(self):
        request_match(self.a, MatchRequest.SHARE)  # older, no topic
        request_match(self.b, MatchRequest.SHARE, self.school)
        _, conv = request_match(self.c, MatchRequest.LISTEN, self.school)
        self.assertEqual(conv.user_one, self.b)

    def test_blocked_users_never_match_either_direction(self):
        Block.objects.create(blocker=self.b, blocked=self.a)
        request_match(self.a, MatchRequest.SHARE)
        _, conv = request_match(self.b, MatchRequest.LISTEN)
        self.assertIsNone(conv)

    def test_stale_and_inactive_requests_ignored(self):
        old, _ = request_match(self.a, MatchRequest.SHARE)
        MatchRequest.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(hours=25))
        _, conv = request_match(self.b, MatchRequest.LISTEN)
        self.assertIsNone(conv)
        self.assertEqual(MatchRequest.objects.get(pk=old.pk).status, MatchRequest.EXPIRED)
        request_match(self.c, MatchRequest.SHARE)
        self.c.is_active = False
        self.c.save()
        d = member("d")
        self.assertIsNone(request_match(d, MatchRequest.LISTEN)[1])

    def test_no_second_match_with_active_partner(self):
        request_match(self.a, MatchRequest.SHARE)
        request_match(self.b, MatchRequest.LISTEN)  # matched
        request_match(self.a, MatchRequest.SHARE)
        _, conv = request_match(self.b, MatchRequest.LISTEN)
        self.assertIsNone(conv)


class ChatTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a, cls.b, cls.c = member("a"), member("b"), member("c")
        cls.mod = User.objects.create_user("mod", "mod@example.com", "pass12345!", role=User.MODERATOR)
        cls.conv = Conversation.objects.create(user_one=cls.a, user_two=cls.b)

    def test_login_and_role_required(self):
        for name, args in [("connect:home", []), ("connect:chats", []), ("connect:chat", [self.conv.pk]),
                           ("connect:poll", [self.conv.pk])]:
            r = self.client.get(reverse(name, args=args))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/login/", r["Location"])
        self.client.force_login(self.mod)
        self.assertEqual(self.client.get(reverse("connect:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("connect:chat", args=[self.conv.pk])).status_code, 403)

    def test_outsider_gets_404_everywhere(self):
        self.client.force_login(self.c)
        for name in ("connect:chat", "connect:poll"):
            self.assertEqual(self.client.get(reverse(name, args=[self.conv.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("connect:chat", args=[self.conv.pk]), {"content": "hi there"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("connect:end", args=[self.conv.pk])).status_code, 404)
        self.assertEqual(Message.objects.count(), 0)

    def test_send_message_validation(self):
        self.client.force_login(self.a)
        url = reverse("connect:chat", args=[self.conv.pk])
        r = self.client.post(url, {"content": "  hello  "})
        self.assertRedirects(r, url)
        self.assertEqual(Message.objects.get().content, "hello")
        for bad in ["", "   ", "x" * 501]:
            self.client.post(url, {"content": bad})
        self.assertEqual(Message.objects.count(), 1)

    def test_message_html_is_escaped(self):
        Message.objects.create(conversation=self.conv, sender=self.a, content="<script>alert(1)</script>")
        self.client.force_login(self.b)
        page = self.client.get(reverse("connect:chat", args=[self.conv.pk]))
        self.assertNotContains(page, "<script>alert(1)</script>")
        self.assertContains(page, "&lt;script&gt;")

    def test_poll_returns_only_newer_messages(self):
        m1 = Message.objects.create(conversation=self.conv, sender=self.a, content="one")
        m2 = Message.objects.create(conversation=self.conv, sender=self.b, content="two")
        self.client.force_login(self.a)
        data = self.client.get(reverse("connect:poll", args=[self.conv.pk]), {"after": m1.pk}).json()
        self.assertEqual([m["content"] for m in data["messages"]], ["two"])
        self.assertFalse(data["messages"][0]["mine"])
        self.assertTrue(data["messages"][0]["report_url"])
        self.assertEqual(self.client.get(reverse("connect:poll", args=[self.conv.pk]), {"after": "²"}).status_code, 200)

    def test_actions_are_post_only_and_end_blocks_sending(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("connect:end", args=[self.conv.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse("connect:cancel")).status_code, 405)
        self.client.post(reverse("connect:end", args=[self.conv.pk]))
        self.conv.refresh_from_db()
        self.assertFalse(self.conv.is_active)
        self.client.post(reverse("connect:chat", args=[self.conv.pk]), {"content": "still there?"})
        self.assertEqual(Message.objects.count(), 0)

    def test_csrf_enforced_on_send(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.a)
        r = client.post(reverse("connect:chat", args=[self.conv.pk]), {"content": "hello"})
        self.assertEqual(r.status_code, 403)

    def test_home_request_flow_and_cancel(self):
        self.client.force_login(self.c)
        r = self.client.post(reverse("connect:home"), {"role": "share"})
        self.assertRedirects(r, reverse("connect:home"))
        self.assertContains(self.client.get(reverse("connect:home")), "Waiting for a match")
        self.client.post(reverse("connect:cancel"))
        self.assertEqual(MatchRequest.objects.get().status, MatchRequest.CANCELLED)
        self.assertEqual(self.client.post(reverse("connect:home"), {"role": "bogus"}).status_code, 200)

    def test_home_post_matches_and_opens_chat(self):
        request_match(self.c, MatchRequest.LISTEN)
        d = member("d")
        self.client.force_login(d)
        r = self.client.post(reverse("connect:home"), {"role": "share"})
        conv = Conversation.objects.exclude(pk=self.conv.pk).get()
        self.assertRedirects(r, reverse("connect:chat", args=[conv.pk]))

    def test_chat_list_shows_only_own_chats(self):
        Message.objects.create(conversation=self.conv, sender=self.a, content="private hello")
        self.client.force_login(self.a)
        self.assertContains(self.client.get(reverse("connect:chats")), "private hello")
        self.client.force_login(self.c)
        self.assertNotContains(self.client.get(reverse("connect:chats")), "private hello")
