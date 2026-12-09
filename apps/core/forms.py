from django import forms

from apps.core.models import City, State


class LocationSelectionForm(forms.Form):
    """Validates a header or filter-bar location choice (All India, State, or City)."""

    state = forms.ModelChoiceField(
        queryset=State.objects.all(),
        required=False,
        empty_label="All India",
    )
    city = forms.ModelChoiceField(
        queryset=City.objects.all(),
        required=False,
        empty_label="All cities in state",
    )

    def clean(self):
        cleaned_data = super().clean()
        state = cleaned_data.get("state")
        city = cleaned_data.get("city")

        if city and not state:
            cleaned_data["state"] = city.state
        elif city and state and city.state_id != state.id:
            self.add_error("city", "Selected city does not belong to the chosen state.")

        return cleaned_data
