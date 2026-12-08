from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import urlencode

from board.models import Rant
from connect.models import Conversation
from safety.models import Report
from wellbeing.models import Feedback, MoodCheckIn
from board.views import PER_PAGE, _all_rants, decorate, latest_rants, rants_by

from .decorators import role_required
from .forms import ProfileForm, RegisterForm
from .models import Tag, User


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:  # username/email taken between validation and save
                form.add_error(None, "That username or email was just taken. Please try another.")
            else:
                messages.success(request, "Account created! You can now log in.")
                return redirect("login")
        messages.error(request, "Please fix the errors below.")
    else:
        form = RegisterForm()
    return render(request, "accounts/register.html", {"form": form})


@login_required
def dashboard(request):
    """Sends each user to the dashboard for their role."""
    if request.user.role == User.MODERATOR:
        return redirect("moderator_dashboard")
    return redirect("member_dashboard")


@role_required(User.MEMBER)
def member_dashboard(request):
    return render(
        request,
        "accounts/member_dashboard.html",
        {
            "latest": latest_rants(request.user),
            "my_count": Rant.objects.filter(author=request.user).count(),
            "today_mood": MoodCheckIn.objects.select_related("mood")
            .filter(user=request.user, date=timezone.localdate()).first(),
            "active_chats": Conversation.for_user(request.user).filter(ended_at__isnull=True).count(),
        },
    )


def _category_counts(qs):
    """Count rants per category (the rant's mood tag). Returns (categories, uncategorized_count)."""
    counts = {
        row["mood_id"]: row["n"]
        for row in qs.order_by().values("mood_id").annotate(n=Count("id"))
    }
    tags = Tag.objects.filter(Q(kind=Tag.MOOD) | Q(pk__in=[k for k in counts if k is not None]))
    categories = [{"id": t.pk, "name": t.name, "count": counts.get(t.pk, 0)} for t in tags]
    return categories, counts.get(None, 0)


@role_required(User.MODERATOR)
def moderator_dashboard(request):
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    stats = {
        "total": Rant.objects.count(),
        "anonymous": Rant.objects.filter(is_anonymous=True).count(),
        "today": Rant.objects.filter(created_at__gte=start).count(),
    }
    categories, uncategorized = _category_counts(_all_rants())
    return render(
        request,
        "accounts/moderator_dashboard.html",
        {
            "latest": latest_rants(request.user, limit=5),
            "stats": stats,
            "categories": [c for c in categories if c["count"]],
            "uncategorized": uncategorized,
            "open_reports": Report.objects.filter(status=Report.OPEN).count(),
            "feedback": Feedback.objects.aggregate(
                n=Count("id"), ease=Avg("ease_of_use"), helpful=Avg("helpfulness"), safe=Avg("felt_safe")
            ),
        },
    )


@role_required(User.MODERATOR)
def moderator_rants(request):
    """Moderator-only list of rants. ?type=anonymous and ?category=<mood id>|none narrow it down."""
    qs = _all_rants()

    kind = "anonymous" if request.GET.get("type") == "anonymous" else "all"
    if kind == "anonymous":
        qs = qs.filter(is_anonymous=True)

    # Category counts follow the type filter, so the chips always match the list.
    categories, uncategorized = _category_counts(qs)
    type_total = sum(c["count"] for c in categories) + uncategorized

    category = request.GET.get("category", "")
    category_name = ""
    if category == "none":
        qs = qs.filter(mood__isnull=True)
        category_name = "Uncategorized"
    elif category.isascii() and category.isdecimal() and len(category) <= 9:
        qs = qs.filter(mood_id=int(category))
        category_name = next((c["name"] for c in categories if c["id"] == int(category)), "")
        if not category_name:
            category = ""
    else:
        category = ""

    page = Paginator(qs, PER_PAGE).get_page(request.GET.get("page"))
    page.object_list = decorate(page.object_list, request.user)

    params = {}
    if kind == "anonymous":
        params["type"] = "anonymous"
    if category:
        params["category"] = category

    return render(
        request,
        "accounts/moderator_rants.html",
        {
            "page": page,
            "kind": kind,
            "category": category,
            "category_name": category_name,
            "categories": categories,
            "uncategorized": uncategorized,
            "type_total": type_total,
            "all_total": Rant.objects.count(),
            "anonymous_total": Rant.objects.filter(is_anonymous=True).count(),
            "querystring": urlencode(params),
            "heading": "Anonymous rants" if kind == "anonymous" else "All rants",
        },
    )


@login_required
def profile(request):
    return render(
        request,
        "accounts/profile.html",
        {"profile_user": request.user, "my_rants": rants_by(request.user)},
    )


@login_required
def edit_profile(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error("email", "This email is already used by another account.")
            else:
                messages.success(request, "Profile updated successfully.")
                return redirect("profile")
        messages.error(request, "Please fix the errors below.")
    else:
        form = ProfileForm(instance=request.user)
    return render(request, "accounts/edit_profile.html", {"form": form})