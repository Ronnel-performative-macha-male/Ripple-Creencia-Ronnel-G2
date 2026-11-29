from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from board.models import Rant
from board.views import latest_rants, rants_by

from .decorators import role_required
from .forms import ProfileForm, RegisterForm
from .models import User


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
        {"latest": latest_rants(request.user), "my_count": Rant.objects.filter(author=request.user).count()},
    )


@role_required(User.MODERATOR)
def moderator_dashboard(request):
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    stats = {
        "total": Rant.objects.count(),
        "anonymous": Rant.objects.filter(is_anonymous=True).count(),
        "today": Rant.objects.filter(created_at__gte=start).count(),
    }
    return render(
        request,
        "accounts/moderator_dashboard.html",
        {"latest": latest_rants(request.user, limit=5), "stats": stats},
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