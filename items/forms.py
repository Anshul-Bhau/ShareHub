from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.utils import timezone

from .models import BorrowRequest, Issue, Item, ItemWanted, LoanExtension, Profile, WantedOffer

INPUT_CLASS = (
    'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm '
    'text-slate-900 placeholder-slate-400 focus:border-emerald-500 '
    'focus:outline-none focus:ring-2 focus:ring-emerald-500/20'
)


def _apply_input_styles(form):
    for field in form.fields.values():
        existing = field.widget.attrs.get('class', '')
        field.widget.attrs['class'] = f'{INPUT_CLASS} {existing}'.strip()


class SignupForm(UserCreationForm):
    email = forms.EmailField(required=False)
    area = forms.CharField(
        label='Neighbourhood / Area',
        max_length=120,
        required=True,
        help_text='e.g. Block A, Green Park, Maple Street',
    )
    phone = forms.CharField(
        label='Phone Number',
        max_length=30,
        required=True,
        help_text='Shared only with borrowers whose request you approve.',
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email', 'area', 'phone')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_input_styles(self)

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.area = self.cleaned_data['area'].strip()
            profile.phone = self.cleaned_data['phone'].strip()
            profile.save()
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ('area', 'phone')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_input_styles(self)


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ('title', 'description', 'category', 'condition', 'area', 'min_trust_level', 'photo')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['min_trust_level'].required = False
        _apply_input_styles(self)

    def clean_min_trust_level(self):
        return self.cleaned_data.get('min_trust_level') or Item.MinTrustLevel.ANYONE


class BorrowRequestForm(forms.ModelForm):
    class Meta:
        model = BorrowRequest
        fields = ('requested_from', 'due_date', 'message')
        widgets = {
            'requested_from': forms.DateInput(attrs={'type': 'date'}),
            'due_date': forms.DateInput(attrs={'type': 'date'}),
            'message': forms.Textarea(
                attrs={
                    'rows': 3,
                    'placeholder': 'Briefly share how you will use it and when you can pick it up.',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_input_styles(self)

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get('requested_from')
        due = cleaned_data.get('due_date')
        today = timezone.localdate()

        if start and start < today:
            self.add_error('requested_from', 'Start date cannot be in the past.')
        if start and due and due < start:
            self.add_error('due_date', 'Return due date must be on or after the start date.')
        return cleaned_data


class BorrowerRatingForm(forms.ModelForm):
    borrower_rating = forms.ChoiceField(
        choices=[(i, f'{i} ★') for i in range(5, 0, -1)],
        label='Rating',
    )

    class Meta:
        model = BorrowRequest
        fields = ('borrower_rating', 'rating_comment')
        widgets = {
            'rating_comment': forms.TextInput(
                attrs={'placeholder': 'Optional comment (e.g. Returned clean and on time)'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_input_styles(self)


class IssueForm(forms.ModelForm):
    class Meta:
        model = Issue
        fields = ('category', 'description')
        widgets = {
            'description': forms.Textarea(
                attrs={
                    'rows': 4,
                    'placeholder': 'Describe what happened so your Community Manager can help.',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_input_styles(self)


class ItemWantedForm(forms.ModelForm):
    class Meta:
        model = ItemWanted
        fields = ('title', 'description', 'category', 'area', 'needed_from', 'needed_until')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Optional details...'}),
            'needed_from': forms.DateInput(attrs={'type': 'date'}),
            'needed_until': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_input_styles(self)

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get('needed_from')
        until = cleaned_data.get('needed_until')
        today = timezone.localdate()

        if start and start < today:
            self.add_error('needed_from', 'Needed from date cannot be in the past.')
        if start and until and until < start:
            self.add_error('needed_until', 'Needed until date must be on or after needed from date.')
        return cleaned_data


class WantedOfferForm(forms.ModelForm):
    class Meta:
        model = WantedOffer
        fields = ('item', 'message')
        widgets = {
            'message': forms.Textarea(
                attrs={
                    'rows': 3,
                    'placeholder': 'Let the requester know when and where they can pick it up.',
                }
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields['item'].queryset = Item.objects.filter(owner=user).order_by('title')
        else:
            self.fields['item'].queryset = Item.objects.none()
        self.fields['item'].required = False
        self.fields['item'].empty_label = 'Message only (no listed item)'
        _apply_input_styles(self)

    def clean(self):
        cleaned_data = super().clean()
        item = cleaned_data.get('item')
        message = (cleaned_data.get('message') or '').strip()
        if not item and not message:
            raise forms.ValidationError('Please select one of your items or write a message.')
        return cleaned_data


class LoanExtensionForm(forms.ModelForm):
    class Meta:
        model = LoanExtension
        fields = ('requested_due_date', 'reason')
        widgets = {
            'requested_due_date': forms.DateInput(attrs={'type': 'date'}),
            'reason': forms.TextInput(attrs={'placeholder': 'Optional reason for extension'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_input_styles(self)
