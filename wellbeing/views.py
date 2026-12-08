from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.models import User

from .forms import FeedbackForm, MoodCheckInForm
from .models import MoodCheckIn

HISTORY_DAYS = 14


def current_streak(user, today=None):
    """Consecutive days with a check-in, ending today (or yesterday if today isn't done yet)."""
    today = today or timezone.localdate()
    days = set(
        MoodCheckIn.objects.filter(user=user, date__gte=today - timedelta(days=400)).values_list("date", flat=True)
    )
    day = today if today in days else today - timedelta(days=1)
    streak = 0
    while day in days:
        streak += 1
        day -= timedelta(days=1)
    return streak


@role_required(User.MEMBER)
def mood_checkin(request):
    today = timezone.localdate()
    existing = MoodCheckIn.objects.select_related("mood").filter(user=request.user, date=today).first()
    if request.method == "POST":
        form = MoodCheckInForm(request.POST, instance=existing)
        if form.is_valid():
            try:
                with transaction.atomic():
                    checkin = form.save(commit=False)
                    checkin.user = request.user
                    checkin.date = today
                    checkin.save()
            except IntegrityError:  # double submit created today's row first
                messages.error(request, "Your check-in was already recorded. Please try again.")
            else:
                messages.success(request, "Check-in saved." if existing is None else "Today's check-in updated.")
                return redirect("wellbeing:mood")
        else:
            messages.error(request, "Please fix the errors below.")
    else:
        form = MoodCheckInForm(instance=existing)

    start = today - timedelta(days=HISTORY_DAYS - 1)
    by_date = {c.date: c for c in MoodCheckIn.objects.select_related("mood").filter(user=request.user, date__gte=start)}
    history = [(start + timedelta(days=i), by_date.get(start + timedelta(days=i))) for i in range(HISTORY_DAYS)]
    history.reverse()  # newest first
    return render(request, "wellbeing/mood.html", {
        "form": form,
        "today_checkin": existing,
        "history": history,
        "streak": current_streak(request.user, today),
        "total": MoodCheckIn.objects.filter(user=request.user).count(),
    })


def resources(request):
    """Static hotline page. Public on purpose: help must be reachable without logging in."""
    return render(request, "wellbeing/resources.html")


@login_required
def feedback(request):
    if request.method == "POST":
        form = FeedbackForm(request.POST)
        if form.is_valid():
            item = form.save(commit=False)
            item.user = request.user
            item.save()
            messages.success(request, "Thank you! Your feedback was sent.")
            return redirect("dashboard")
        messages.error(request, "Please fix the errors below.")
    else:
        form = FeedbackForm()
    return render(request, "wellbeing/feedback.html", {"form": form})
