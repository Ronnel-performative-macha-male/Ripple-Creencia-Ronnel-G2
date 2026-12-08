from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from accounts.models import Tag, User

from safety.models import Block

from .forms import RantForm
from .models import Rant, Reaction

PER_PAGE = 10


def decorate(rants, user):
    """Attach per-user display flags to each rant (what this user may see or do)."""
    rants = list(rants)
    is_mod = user.role == User.MODERATOR
    ids = [r.pk for r in rants]
    # Two queries for the whole page (no per-rant queries).
    mine = dict(Reaction.objects.filter(user=user, rant_id__in=ids).values_list("rant_id", "kind"))
    totals = {}
    for row in (
        Reaction.objects.filter(rant_id__in=ids).values("rant_id", "kind").annotate(n=Count("id"))
    ):
        totals.setdefault(row["rant_id"], {})[row["kind"]] = row["n"]
    for rant in rants:
        rant.is_mine = rant.author_id == user.id
        rant.can_edit = rant.is_mine
        rant.can_delete = rant.is_mine or is_mod
        # Moderators can see who wrote an anonymous rant (needed to review reports).
        if rant.is_anonymous:
            rant.shown_author = f"Anonymous (posted by {rant.author.username})" if is_mod else "Anonymous"
            if rant.is_mine:
                rant.shown_author = "You (anonymous)"
        else:
            rant.shown_author = "You" if rant.is_mine else rant.author.username
        rant.was_edited = (rant.updated_at - rant.created_at).total_seconds() > 60
        # Reactions: members react to other people's rants; totals are private.
        rant.my_reaction = mine.get(rant.pk, "")
        rant.can_react = user.role == User.MEMBER and not rant.is_mine
        rant.can_report = rant.can_react
        rant.reaction_options = [
            (value, label, rant.my_reaction == value) for value, label in Reaction.KIND_CHOICES
        ]
        rant.show_support = rant.is_mine or is_mod
        counts = totals.get(rant.pk, {})
        rant.support_totals = [(label, counts.get(value, 0)) for value, label in Reaction.KIND_CHOICES]
        rant.support_total = sum(counts.values())
    return rants


def _all_rants():
    return Rant.objects.select_related("author", "mood").order_by("-created_at", "-id")


def _board_rants(user):
    """The board as `user` sees it: public rants by members they blocked are hidden.

    Anonymous rants are never hidden this way, because hiding them would reveal who wrote them.
    """
    qs = _all_rants()
    hidden = Block.blocked_by(user)
    if hidden:
        qs = qs.exclude(is_anonymous=False, author_id__in=hidden)
    return qs


def latest_rants(user, limit=3):
    """Newest rants on the board, prepared for `user` (honours anonymity)."""
    return decorate(_board_rants(user)[:limit], user)


def rants_by(user, limit=10):
    """The user's own newest rants, prepared for display on their profile."""
    return decorate(_all_rants().filter(author=user)[:limit], user)


@login_required
def rant_list(request):
    qs = _board_rants(request.user)
    mood_id = request.GET.get("mood", "")
    # isascii() + isdecimal() + length cap: "²" or a 50-digit number must not crash the page.
    if mood_id.isascii() and mood_id.isdecimal() and len(mood_id) <= 9:
        qs = qs.filter(mood_id=int(mood_id))
    else:
        mood_id = ""
    page = Paginator(qs, PER_PAGE).get_page(request.GET.get("page"))
    page.object_list = decorate(page.object_list, request.user)
    return render(
        request,
        "board/rant_list.html",
        {
            "page": page,
            "moods": Tag.objects.filter(kind=Tag.MOOD),
            "selected_mood": mood_id,
            "heading": "Rant Board",
        },
    )


@login_required
def my_rants(request):
    qs = _all_rants().filter(author=request.user)
    page = Paginator(qs, PER_PAGE).get_page(request.GET.get("page"))
    page.object_list = decorate(page.object_list, request.user)
    return render(
        request,
        "board/rant_list.html",
        {"page": page, "moods": None, "selected_mood": "", "heading": "My rants"},
    )


@login_required
def rant_detail(request, pk):
    rant = decorate([get_object_or_404(_all_rants(), pk=pk)], request.user)[0]
    return render(request, "board/rant_detail.html", {"rant": rant})


@login_required
@require_http_methods(["GET", "POST"])
def rant_create(request):
    if request.method == "POST":
        # Lock the user's row so two simultaneous posts cannot both slip past the daily limit.
        with transaction.atomic():
            User.objects.select_for_update().get(pk=request.user.pk)
            form = RantForm(request.POST, user=request.user)
            if form.is_valid():
                rant = form.save(commit=False)
                rant.author = request.user
                rant.save()
                messages.success(request, "Your rant has been posted.")
                return redirect("board:detail", pk=rant.pk)  # redirect after POST
        messages.error(request, "Please fix the errors below.")
    else:
        form = RantForm(user=request.user)
    return render(request, "board/rant_form.html", {"form": form, "mode": "Post a rant"})


@login_required
@require_http_methods(["GET", "POST"])
def rant_edit(request, pk):
    rant = get_object_or_404(Rant, pk=pk)
    if rant.author_id != request.user.id:
        raise PermissionDenied  # only the author can edit
    if request.method == "POST":
        form = RantForm(request.POST, instance=rant, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                form.save()
            messages.success(request, "Your rant has been updated.")
            return redirect("board:detail", pk=rant.pk)
        messages.error(request, "Please fix the errors below.")
    else:
        form = RantForm(instance=rant, user=request.user)
    return render(request, "board/rant_form.html", {"form": form, "mode": "Edit rant"})


@login_required
@require_http_methods(["GET", "POST"])
def rant_delete(request, pk):
    rant = get_object_or_404(Rant, pk=pk)
    if rant.author_id != request.user.id and request.user.role != User.MODERATOR:
        raise PermissionDenied  # author or moderator only
    if request.method == "POST":
        rant.soft_delete(by=request.user)
        messages.success(request, "The rant has been deleted.")
        return redirect("board:list")
    return render(request, "board/rant_confirm_delete.html", {"rant": rant})


@login_required
@require_POST
def rant_react(request, pk):
    """Heart / hug / "I hear you". Same kind again removes it, another kind changes it."""
    if request.user.role != User.MEMBER:
        raise PermissionDenied  # members only
    rant = get_object_or_404(Rant, pk=pk)
    if rant.author_id == request.user.id:
        messages.error(request, "You can't react to your own rant.")
    else:
        kind = request.POST.get("kind", "")
        if kind not in dict(Reaction.KIND_CHOICES):
            messages.error(request, "That isn't a valid reaction.")
        else:
            try:
                with transaction.atomic():
                    existing = Reaction.objects.select_for_update().filter(rant=rant, user=request.user).first()
                    if existing is None:
                        Reaction.objects.create(rant=rant, user=request.user, kind=kind)
                        messages.success(request, "Reaction sent.")
                    elif existing.kind == kind:
                        existing.delete()
                        messages.success(request, "Reaction removed.")
                    else:
                        existing.kind = kind
                        existing.save(update_fields=["kind"])
                        messages.success(request, "Reaction changed.")
            except IntegrityError:  # double-click race on the unique (rant, user) rule
                messages.error(request, "Your reaction was already recorded.")
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = ""
    return redirect(target or "board:detail", **({} if target else {"pk": rant.pk}))
