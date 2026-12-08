from django import forms

from accounts.models import Tag

from .models import Feedback, MoodCheckIn


class MoodCheckInForm(forms.ModelForm):
    class Meta:
        model = MoodCheckIn
        fields = ("mood", "note")
        labels = {"mood": "How are you feeling today?", "note": "Anything you want to remember? (optional)"}
        widgets = {
            "mood": forms.RadioSelect,
            "note": forms.TextInput(attrs={"maxlength": 200, "placeholder": "A few words about today"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mood"].queryset = Tag.objects.filter(kind=Tag.MOOD)
        self.fields["mood"].empty_label = None
        self.fields["mood"].label_from_instance = lambda tag: tag.name

    def clean_note(self):
        return self.cleaned_data["note"].strip()


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = Feedback
        fields = ("ease_of_use", "helpfulness", "felt_safe", "would_recommend", "comments")
        labels = {
            "ease_of_use": "How easy was Ripple to use? (1 = hard, 5 = very easy)",
            "helpfulness": "How helpful was it for letting things out? (1 = not at all, 5 = very)",
            "felt_safe": "How safe did you feel using it? (1 = not safe, 5 = very safe)",
            "would_recommend": "I would recommend Ripple to a friend",
            "comments": "Anything we should improve? (optional)",
        }
        widgets = {
            "ease_of_use": forms.RadioSelect,
            "helpfulness": forms.RadioSelect,
            "felt_safe": forms.RadioSelect,
            "comments": forms.Textarea(attrs={"rows": 4, "maxlength": 1000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("ease_of_use", "helpfulness", "felt_safe"):
            # No blank "---------" choice: a rating is required.
            self.fields[name].choices = Feedback.RATING_CHOICES
            self.fields[name].required = True

    def clean_comments(self):
        return self.cleaned_data["comments"].strip()
