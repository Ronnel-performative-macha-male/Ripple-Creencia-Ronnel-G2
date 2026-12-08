from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User
from board.models import Rant
from connect.models import Conversation, MatchRequest, Message

from .forms import ReportForm, ResolveForm
from .models import Block, Report

MEMBER_ONLY = role_required(User.MEMBER)
MODERATOR_ONLY = role_required(User.MODERATOR)
PER_PAGE = 15


# ---------------------------------------------------------------- reporting

def _submit_report(request, *, kind, reported_user, target_label, back_url, rant=None, message=None, text=""):
    """Shared GET/POST handling for the three kinds of report."""
    if reported_user.pk == request.user.pk:
        raise PermissionDenied  # nobody reports themselves
    if request.method == "POST":
        form = ReportForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    Report.objects.create(
                        reporter=request.user, kind=kind, reported_user=reported_user, rant=rant, message=message,
                        reported_text=text, reason=form.cleaned_data["reason"], details=form.cleaned_data["details"],
                    )
            except IntegrityError:
                messages.info(request, "You've already reported this. A moderator will review it.")
            else:
                messages.success(request, "Thank you. A moderator will review your report.")
                if form.cleaned_data["reason"] == "self_harm":
                    messages.info(request, "If someone is in danger right now, call 911. Free hotlines are on the Help page.")
            return redirect(back_url)
        messages.error(request, "Please fix the errors below.")
    else:
        form = ReportForm()
    return render(request, "safety/report_form.html", {"form": form, "target_label": target_label, "back_url": back_url})


@MEMBER_ONLY
@require_http_methods(["GET", "POST"])
def report_rant(request, pk):
    rant = get_object_or_404(Rant.objects.select_related("author"), pk=pk)
    return _submit_report(
        request, kind=Report.RANT, reported_user=rant.author, rant=rant, text=rant.content,
        target_label="this rant", back_url=reverse("board:detail", args=[rant.pk]),
    )


def _my_conversation(request, pk):
    conversation = get_object_or_404(Conversation.objects.select_related("user_one", "user_two"), pk=pk)
    if not conversation.has_member(request.user):
        raise Http404
    return conversation


@MEMBER_ONLY
@require_http_methods(["GET", "POST"])
def report_message(request, pk):
    message = get_object_or_404(Message.objects.select_related("sender", "conversation"), pk=pk)
    if not message.conversation.has_member(request.user):
        raise Http404
    return _submit_report(
        request, kind=Report.MESSAGE, reported_user=message.sender, message=message, text=message.content,
        target_label="this message", back_url=reverse("connect:chat", args=[message.conversation_id]),
    )


@MEMBER_ONLY
@require_http_methods(["GET", "POST"])
def report_user(request, conversation_pk):
    conversation = _my_conversation(request, conversation_pk)
    partner = conversation.other(request.user)
    return _submit_report(
        request, kind=Report.USER, reported_user=partner, target_label=f"{partner.username}",
        back_url=reverse("connect:chat", args=[conversation.pk]),
    )


# ----------------------------------------------------------------- blocking

@MEMBER_ONLY
@require_POST
def block(request, conversation_pk):
    conversation = _my_conversation(request, conversation_pk)
    partner = conversation.other(request.user)
    with transaction.atomic():
        Block.objects.get_or_create(blocker=request.user, blocked=partner)
        conversation.end(by=request.user)
    messages.success(request, f"{partner.username} is blocked. You won't be matched again and their public rants are hidden from you.")
    return redirect("connect:chats")


@MEMBER_ONLY
def blocked_list(request):
    blocks = Block.objects.filter(blocker=request.user).select_related("blocked")
    return render(request, "safety/blocked.html", {"blocks": blocks})


@MEMBER_ONLY
@require_POST
def unblock(request, pk):
    block_row = get_object_or_404(Block, pk=pk, blocker=request.user)  # only your own blocks
    name = block_row.blocked.username
    block_row.delete()
    messages.success(request, f"{name} was unblocked.")
    return redirect("safety:blocked")


# --------------------------------------------------------- moderator review

@MODERATOR_ONLY
def queue(request):
    status = request.GET.get("status", Report.OPEN)
    if status not in dict(Report.STATUS_CHOICES) and status != "all":
        status = Report.OPEN
    qs = Report.objects.select_related("reporter", "reported_user", "rant")
    if status != "all":
        qs = qs.filter(status=status)
    page = Paginator(qs, PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "safety/queue.html", {
        "page": page, "status": status, "open_count": Report.objects.filter(status=Report.OPEN).count(),
        "statuses": [("open", "Open"), ("actioned", "Action taken"), ("dismissed", "Dismissed"), ("all", "All")],
    })


def _close(report_qs, moderator, status, resolution):
    report_qs.update(status=status, handled_by=moderator, handled_at=timezone.now(), resolution=resolution)


def _can_suspend(target):
    return target.is_active and target.role == User.MEMBER and not target.is_staff and not target.is_superuser


@MODERATOR_ONLY
@require_http_methods(["GET", "POST"])
def report_detail(request, pk):
    report = get_object_or_404(
        Report.objects.select_related("reporter", "reported_user", "handled_by"), pk=pk
    )
    rant = Rant.all_objects.filter(pk=report.rant_id).first() if report.rant_id else None
    can_remove_rant = bool(rant and not rant.is_deleted)
    can_suspend = _can_suspend(report.reported_user)

    if request.method == "POST":
        if report.status != Report.OPEN:
            messages.info(request, "This report was already handled.")
            return redirect("safety:report_detail", pk=pk)
        form = ResolveForm(request.POST)
        action = request.POST.get("action", "")
        if not form.is_valid():
            messages.error(request, "Please fix the errors below.")
        else:
            note = form.cleaned_data["note"]
            with transaction.atomic():
                if action == "dismiss":
                    _close(Report.objects.filter(pk=pk, status=Report.OPEN), request.user, Report.DISMISSED, note or "Dismissed")
                    messages.success(request, "Report dismissed.")
                elif action == "remove_rant" and can_remove_rant:
                    rant.soft_delete(by=request.user)
                    # Resolve every open report about the same rant at once.
                    _close(Report.objects.filter(rant=rant, status=Report.OPEN), request.user, Report.ACTIONED,
                           note or "Rant removed")
                    messages.success(request, "Rant removed and related reports closed.")
                elif action == "suspend_user" and can_suspend:
                    target = report.reported_user
                    target.is_active = False
                    target.save(update_fields=["is_active"])
                    for conv in Conversation.for_user(target).filter(ended_at__isnull=True):
                        conv.end(by=request.user)
                    MatchRequest.objects.filter(user=target, status=MatchRequest.WAITING).update(status=MatchRequest.CANCELLED)
                    _close(Report.objects.filter(reported_user=target, status=Report.OPEN), request.user,
                           Report.ACTIONED, note or "Account suspended")
                    messages.success(request, f"{target.username} was suspended and their chats ended.")
                else:
                    messages.error(request, "That action isn't available for this report.")
                    return redirect("safety:report_detail", pk=pk)
            return redirect("safety:queue")
    else:
        form = ResolveForm()

    return render(request, "safety/report_detail.html", {
        "report": report, "rant": rant, "form": form,
        "can_remove_rant": can_remove_rant, "can_suspend": can_suspend,
    })
