from django.core.management.base import BaseCommand

from accounts.models import Tag, User
from django.utils import timezone

from board.models import Rant, Reaction
from connect.models import Conversation, Message
from wellbeing.models import MoodCheckIn

# Test accounts only (same ones listed in the README and the SRS).
# Passwords are test passwords for the demo deployment, not real users.
DEMO_ACCOUNTS = [
    {"username": "testmoderator", "email": "testmoderator@example.com", "first_name": "Test",
     "last_name": "Moderator", "role": User.MODERATOR, "password": "Ripple#Mod1"},
    {"username": "testmember", "email": "testmember@example.com", "first_name": "Test",
     "last_name": "Member", "role": User.MEMBER, "password": "Ripple#Member1"},
    {"username": "testmember2", "email": "testmember2@example.com", "first_name": "Second",
     "last_name": "Member", "role": User.MEMBER, "password": "Ripple#Member2"},
]

# (author, mood tag, title, content, anonymous)
SAMPLE_RANTS = [
    ("testmember", "Stressed", "Finals week",
     "Finals week is crushing me and I can't focus on anything. Too many deadlines at once.", False),
    ("testmember", "Lonely", "",
     "Missing home today. Calling my family helped a little but the room still feels quiet.", True),
    ("testmember2", "Tired", "Group chats",
     "Nobody told me adulting meant this many group chats and zero free time. I am so tired.", False),
    ("testmember2", "Anxious", "",
     "Anyone else anxious about what comes after graduation? I keep spiraling at night.", True),
    ("testmember", "Hopeful", "Small win",
     "I finally finished my project demo today. Feeling hopeful for the first time this week!", False),
]


class Command(BaseCommand):
    help = "Create test accounts (one per role) and sample rants. Safe to run on every deploy."

    def handle(self, *args, **options):
        users = {}
        for data in DEMO_ACCOUNTS:
            data = dict(data)
            password = data.pop("password")
            user, created = User.objects.get_or_create(username=data["username"], defaults=data)
            if user.role != data["role"]:
                user.role = data["role"]
            user.set_password(password)  # keep the documented test password valid
            user.save()
            users[user.username] = user
            self.stdout.write(f"{user.username} ({user.role}): {'created' if created else 'updated'}")

        # Sample rants only when the board is nearly empty (never duplicates real data).
        if Rant.all_objects.count() < 3:
            rants = []
            for author, mood, title, content, anon in SAMPLE_RANTS:
                rants.append(Rant.objects.create(
                    author=users[author], title=title, content=content, is_anonymous=anon,
                    mood=Tag.objects.filter(name=mood, kind=Tag.MOOD).first(),
                ))
            # Members react to other members' rants (reactions are private to author/moderator).
            Reaction.objects.get_or_create(rant=rants[0], user=users["testmember2"], defaults={"kind": Reaction.HUG})
            Reaction.objects.get_or_create(rant=rants[2], user=users["testmember"], defaults={"kind": Reaction.HEAR})
            Reaction.objects.get_or_create(rant=rants[3], user=users["testmember"], defaults={"kind": Reaction.HEART})
            self.stdout.write("Sample rants created.")

        # One mood check-in and one sample chat, so those features can be demonstrated right away.
        mood = Tag.objects.filter(name="Hopeful", kind=Tag.MOOD).first()
        if mood:
            MoodCheckIn.objects.get_or_create(
                user=users["testmember"], date=timezone.localdate(), defaults={"mood": mood, "note": "Demo check-in"}
            )
        if not Conversation.objects.exists():
            chat = Conversation.objects.create(user_one=users["testmember2"], user_two=users["testmember"])
            for sender, text in [
                ("testmember", "Hi, thanks for listening. Finals are really getting to me."),
                ("testmember2", "I hear you. Want to tell me what's weighing on you the most?"),
            ]:
                Message.objects.create(conversation=chat, sender=users[sender], content=text)
            self.stdout.write("Sample chat created.")
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
