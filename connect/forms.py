from datetime import timedelta

from django import forms
from django.utils import timezone

from accounts.models import Tag

from .models import MatchRequest, Message

MESSAGE_RATE_LIMIT = 30  # messages per minute per member


class MatchRequestForm(forms.Form):
    role = forms.ChoiceField(choices=MatchRequest.ROLE_CHOICES, widget=forms.RadioSelect, label="What do you need right now?")
    tag = forms.ModelChoiceField(
        queryset=Tag.objects.all(),
        required=False,
        empty_label="Anything (no preference)",
        label="Topic or mood (optional)",
        help_text="Matches people who picked the same topic, or no topic.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tag"].label_from_instance = lambda tag: f"{tag.name} ({tag.get_kind_display().lower()})"


class MessageForm(forms.Form):
    content = forms.CharField(
        max_length=Message.MAX_LENGTH,
        widget=forms.Textarea(attrs={"rows": 2, "maxlength": Message.MAX_LENGTH, "placeholder": "Write a message", "autocomplete": "off"}),
        label="Message",
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        if not content:
            raise forms.ValidationError("Please write a message.")
        return content

    def clean(self):
        cleaned = super().clean()
        if self.user is not None:
            recent = Message.objects.filter(sender=self.user, created_at__gte=timezone.now() - timedelta(minutes=1)).count()
            if recent >= MESSAGE_RATE_LIMIT:
                raise forms.ValidationError("You're sending messages very quickly. Take a breath and try again in a moment.")
        return cleaned
