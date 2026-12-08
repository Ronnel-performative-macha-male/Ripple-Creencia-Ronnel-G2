from django.contrib import messages
from django.db import IntegrityError
from django.db.models import OuterRef, Subquery
from django.http import Http404, JsonResponse
from django.template.defaultfilters import date as date_filter
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User

from .forms import MatchRequestForm, MessageForm
from .models import Conversation, MatchRequest, Message
from .services import expire_stale_requests, request_match

MEMBER_ONLY = role_required(User.MEMBER)


@MEMBER_ONLY
@require_http_methods(["GET", "POST"])
def home(request):
    expire_stale_requests()
    waiting = MatchRequest.objects.select_related("tag").filter(user=request.user, status=MatchRequest.WAITING).first()

    if request.method == "POST":
        form = MatchRequestForm(request.POST)
        if waiting:
            messages.info(request, "You already have a request waiting.")
            return redirect("connect:home")
        if form.is_valid():
            try:
                _, conversation = request_match(request.user, form.cleaned_data["role"], form.cleaned_data["tag"])
            except (ValueError, IntegrityError):
                messages.info(request, "You already have a request waiting.")
                return redirect("connect:home")
            if conversation:
                messages.success(request, "You've been matched! Say hello.")
                return redirect("connect:chat", pk=conversation.pk)
            messages.success(request, "Request sent. We'll match you as soon as someone compatible is available.")
            return redirect("connect:home")
        messages.error(request, "Please fix the errors below.")
    else:
        form = MatchRequestForm()

    active = Conversation.for_user(request.user).filter(ended_at__isnull=True).count()
    return render(request, "connect/home.html", {"form": form, "waiting": waiting, "active_chats": active})


@MEMBER_ONLY
@require_POST
def cancel(request):
    updated = MatchRequest.objects.filter(user=request.user, status=MatchRequest.WAITING).update(status=MatchRequest.CANCELLED)
    messages.success(request, "Your request was cancelled." if updated else "You had no request waiting.")
    return redirect("connect:home")


@MEMBER_ONLY
def chat_list(request):
    last = Message.objects.filter(conversation=OuterRef("pk")).order_by("-id")
    conversations = (
        Conversation.for_user(request.user)
        .select_related("user_one", "user_two")
        .annotate(last_text=Subquery(last.values("content")[:1]), last_at=Subquery(last.values("created_at")[:1]))
    )
    items = list(conversations)
    # Active chats first, then most recent activity first.
    items.sort(key=lambda c: (not c.is_active, -(c.last_at or c.created_at).timestamp()))
    for c in items:
        c.partner = c.other(request.user)
    return render(request, "connect/chat_list.html", {"conversations": items})


def _get_conversation(request, pk):
    # Not a member -> 404, so the existence of other people's chats isn't revealed.
    conversation = get_object_or_404(Conversation.objects.select_related("user_one", "user_two"), pk=pk)
    if not conversation.has_member(request.user):
        raise Http404
    return conversation


def _serialize(message, user):
    return {
        "id": message.pk,
        "mine": message.sender_id == user.pk,
        "content": message.content,
        "time": date_filter(timezone.localtime(message.created_at), "M j, g:i A"),
        "report_url": "" if message.sender_id == user.pk else reverse("safety:report_message", args=[message.pk]),
    }


@MEMBER_ONLY
@require_http_methods(["GET", "POST"])
def chat(request, pk):
    conversation = _get_conversation(request, pk)
    partner = conversation.other(request.user)

    if request.method == "POST":
        if not conversation.is_active:
            messages.error(request, "This chat has ended.")
            return redirect("connect:chat", pk=pk)
        form = MessageForm(request.POST, user=request.user)
        if form.is_valid():
            Message.objects.create(conversation=conversation, sender=request.user, content=form.cleaned_data["content"])
            return redirect("connect:chat", pk=pk)  # redirect after POST
        for error in form.non_field_errors() or form.errors.get("content", []):
            messages.error(request, error)
        return redirect("connect:chat", pk=pk)

    thread = list(conversation.messages.select_related("sender").order_by("-id")[:100])
    thread.reverse()
    return render(request, "connect/chat.html", {
        "conversation": conversation,
        "partner": partner,
        "thread": thread,
        "last_id": thread[-1].pk if thread else 0,
        "form": MessageForm(user=request.user),
    })


@MEMBER_ONLY
@require_GET
def poll(request, pk):
    """JSON of messages newer than ?after=<id>; the chat page polls this every few seconds."""
    conversation = _get_conversation(request, pk)
    after = request.GET.get("after", "")
    after = int(after) if after.isascii() and after.isdecimal() and len(after) <= 12 else 0
    new = conversation.messages.filter(id__gt=after).order_by("id")[:100]
    return JsonResponse({"active": conversation.is_active, "messages": [_serialize(m, request.user) for m in new]})


@MEMBER_ONLY
@require_POST
def end(request, pk):
    conversation = _get_conversation(request, pk)
    conversation.end(by=request.user)
    messages.success(request, "Chat ended. You can start a new match any time.")
    return redirect("connect:chats")
