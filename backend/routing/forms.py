from datetime import timedelta

from django import forms
from django.utils import timezone

from .geo import haversine_mi


class PlanForm(forms.Form):
    origin_lat = forms.FloatField(min_value=-90, max_value=90)
    origin_lon = forms.FloatField(min_value=-180, max_value=180)
    destination_lat = forms.FloatField(min_value=-90, max_value=90)
    destination_lon = forms.FloatField(min_value=-180, max_value=180)
    departure = forms.DateTimeField()
    load_lb = forms.IntegerField(min_value=0, max_value=80_000)
    interval_mi = forms.TypedChoiceField(choices=[(10, "10"), (25, "25"), (50, "50")], coerce=int)

    def clean_departure(self):
        value = self.cleaned_data["departure"]
        now = timezone.now()
        if value < now - timedelta(hours=1):
            raise forms.ValidationError("Departure can't be in the past.")
        if value > now + timedelta(days=7):
            raise forms.ValidationError("Departure must be within the next 7 days (forecast range).")
        return value

    def clean(self):
        data = super().clean()
        keys = ("origin_lat", "origin_lon", "destination_lat", "destination_lon")
        if all(k in data for k in keys):
            if haversine_mi(*(data[k] for k in keys)) < 5:
                raise forms.ValidationError("Origin and destination are too close together.")
        return data
