from django import forms

from .models import Report


class ReportForm(forms.Form):
    reason = forms.ChoiceField(choices=Report.REASON_CHOICES, widget=forms.RadioSelect, label="Why are you reporting this?")
    details = forms.CharField(
        required=False, max_length=500, label="Tell the moderators more (optional)",
        widget=forms.Textarea(attrs={"rows": 4, "maxlength": 500}),
    )

    def clean_details(self):
        return self.cleaned_data["details"].strip()


class ResolveForm(forms.Form):
    note = forms.CharField(
        required=False, max_length=150, label="Note (optional)",
        widget=forms.TextInput(attrs={"maxlength": 150, "placeholder": "Short note for the record"}),
    )

    def clean_note(self):
        return self.cleaned_data["note"].strip()
