from django import forms
from Base.models import *


class IndicatorForm(forms.ModelForm):
    class Meta:
        model = Indicator
        fields = '__all__'
        widgets = {
            'title_ENG': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Indicator title'}),
            'title_AMH': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Title in Amharic'}),
            'code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Code (optional)'}),
            'rank': forms.NumberInput(attrs={'class': 'form-control'}),
            'for_category': forms.SelectMultiple(attrs={'class': 'form-control js-choice'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'measurement_units': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Unit'}),
            'measurement_units_quarter': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Quarter unit'}),
            'measurement_units_month': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Month unit'}),
            'frequency': forms.Select(attrs={'class': 'form-control'}, choices=Indicator.FREQUENCY_CHOICES),
            'source': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'methodology': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'disaggregation_dimensions': forms.TextInput(attrs={'class': 'form-control'}),
            'time_coverage_start_year': forms.Select(attrs={'class': 'form-control'}),
            'time_coverage_end_year': forms.Select(attrs={'class': 'form-control'}),
            'data_type': forms.Select(attrs={'class': 'form-control'}, choices=Indicator.DATA_TYPE_CHOICE),
            'responsible_entity': forms.TextInput(attrs={'class': 'form-control'}),
            'tags': forms.TextInput(attrs={'class': 'form-control'}),
            'sdg_link': forms.TextInput(attrs={'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-control'}, choices=Indicator.STATUS_CHOICE),
            'version': forms.NumberInput(attrs={'class': 'form-control'}),
            'collection_Instrument': forms.TextInput(attrs={'class': 'form-control'}),
            'parent': forms.Select(attrs={'class': 'form-control js-choice'}),
            'kpi_characteristics': forms.Select(attrs={'class': 'form-control'}, choices=Indicator.KPI_CHARACTERISTIC_CHOICES),
            'is_dashboard_visible': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_public': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'main_parent': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Listed topic by topic, so the category picker can group them.
        self.fields['for_category'].queryset = (
            Category.objects.select_related('topic').order_by('topic__rank', 'topic__title_ENG', 'rank', 'name_ENG')
        )
        # The order of indicators is set by dragging rows in the list, not typed in here.
        self.fields['rank'].required = False

    def clean_rank(self):
        rank = self.cleaned_data.get('rank')
        if rank is not None:
            return rank
        if self.instance.pk:
            return self.instance.rank                      # editing: keep its place
        last = Indicator.objects.order_by('-rank').values_list('rank', flat=True).first()
        return (last or 0) + 1                            # new: goes to the end of the list



class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = '__all__'
        widgets = {
            'title_ENG': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter English Title'}),
            'title_AMH': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter Amharic Title'}),
            'topic': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'document_category': forms.Select(attrs={'class': 'form-select'}),
            'file_type': forms.Select(attrs={'class': 'form-select'}),
            'file': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'is_verified': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


############ Projects ##################

class ProjectInitiativesForm(forms.ModelForm):
    class Meta:
        model = ProjectInitiatives
        fields = ['title_ENG', 'title_AMH', 'description' , 'image' , 'image_icons'  ] # Specify the fields you want in the form
        widgets = {
            'title_ENG': forms.TextInput(attrs={'class': 'form-control'}),
            'title_AMH': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control'}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'image_icons': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }
    

class SubProjectForm(forms.ModelForm):
    class Meta:
        model = SubProject
        fields = ['title_ENG', 'title_AMH', 'description']  # Specify the fields you want in the form
        widgets = {
            'title_ENG': forms.TextInput(attrs={'class': 'form-control'}),
            'title_AMH': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control'}),
        }


class SubProjectDetailForm(forms.ModelForm):
    """Edit a sub-project's own fields (incl. images) inline on the detail page."""
    class Meta:
        model = SubProject
        fields = ['title_ENG', 'title_AMH', 'description', 'image', 'image_icons']
        widgets = {
            'title_ENG': forms.TextInput(attrs={'class': 'form-control'}),
            'title_AMH': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'image_icons': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }

class TopicForm(forms.ModelForm):
    """A topic, as created and edited in Data Management."""

    class Meta:
        model = Topic
        fields = [
            'title_ENG', 'title_AMH', 'description', 'rank',
            'is_dashboard', 'is_mobile_dashaboard_overview', 'is_initiative',
            'image', 'image_icons', 'background_image',
        ]
        labels = {
            'title_ENG': 'Title (English)',
            'title_AMH': 'Title (Amharic)',
            'rank': 'Rank',
            'is_dashboard': 'On the dashboard',
            'is_mobile_dashaboard_overview': 'On the mobile overview',
            'is_initiative': 'Initiative',
            'image': 'Image',
            'image_icons': 'Icon image',
            'background_image': 'Background image',
        }
        help_texts = {
            'rank': 'Lower numbers are listed first.',
            'is_initiative': 'An initiative is kept apart from the regular topics.',
        }
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}


class CategoryForm(forms.ModelForm):
    """A category, as created and edited in Data Management."""

    class Meta:
        model = Category
        fields = ['name_ENG', 'name_AMH', 'code', 'topic', 'rank', 'is_reginal', 'is_dashboard_visible']
        labels = {
            'name_ENG': 'Name (English)',
            'name_AMH': 'Name (Amharic)',
            'code': 'Code',
            'topic': 'Topic',
            'rank': 'Rank',
            'is_reginal': 'Regional',
            'is_dashboard_visible': 'On the dashboard',
        }
        help_texts = {
            'code': 'Up to 10 characters. It starts the code of every indicator in the category, for example TR.',
            'rank': 'Lower numbers are listed first.',
            'is_reginal': 'Its indicators are reported region by region.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['topic'].required = True
        self.fields['topic'].empty_label = 'Choose a topic'



class UserAccountForm(forms.Form):
    """One account under User Management: who they are and which categories (and, for administrators,
    projects) they are given. The view decides the role; see views.manage_user_form."""
    first_name = forms.CharField(max_length=150, label='First name')
    last_name = forms.CharField(max_length=150, label='Last name')
    email = forms.EmailField(label='Email', help_text='They sign in with this address.')
    ROLES = [
        ('admin', 'Administrator', 'Sees and changes everything, including users.'),
        ('manager', 'Category manager', 'Answers for the categories you choose.'),
        ('importer', 'Data importer', 'Enters figures for a category manager.'),
    ]
    role = forms.ChoiceField(choices=[(key, label) for key, label, _ in ROLES], widget=forms.RadioSelect)
    reports_to = forms.ModelChoiceField(queryset=None, required=False, label='Reports to', empty_label='Choose a category manager')
    categories = forms.ModelMultipleChoiceField(queryset=None, required=False, widget=forms.CheckboxSelectMultiple)
    projects = forms.ModelMultipleChoiceField(queryset=None, required=False, widget=forms.CheckboxSelectMultiple)
    is_active = forms.BooleanField(required=False, label='Account is active', help_text='Turn off to stop this person signing in. Their past entries stay.')

    reset_password = forms.BooleanField(required=False, label='Create a new password', help_text='For someone who cannot sign in. The new password is shown to you once after saving.')

    def __init__(self, *args, instance=None, editor=None, categories=None, projects=None, **kwargs):
        self.instance = instance
        initial = kwargs.setdefault('initial', {})
        if instance:
            initial.update({
                'first_name': instance.first_name, 'last_name': instance.last_name, 'email': instance.email,
                'is_active': instance.is_active,
                'categories': list(instance.managed_categories.values_list('category_id', flat=True)),
                'projects': list(instance.managed_projects.values_list('id', flat=True)),
            })
            initial['role'] = 'admin' if instance.is_superuser else 'manager' if instance.is_category_manager else 'importer' if instance.is_importer else ''
            initial['reports_to'] = instance.manager_id
        else:
            initial.setdefault('role', 'manager')
        super().__init__(*args, **kwargs)
        self.fields['categories'].queryset = categories
        # Only an administrator chooses roles, and never their own: nobody removes their own access by accident.
        from UserManagement.models import CustomUser
        if not (editor and editor.is_superuser) or (instance and instance.pk == editor.pk):
            del self.fields['role'], self.fields['reports_to']
        else:
            managers = CustomUser.objects.filter(is_category_manager=True, is_active=True)
            if instance:
                managers = managers.exclude(pk=instance.pk)
            self.fields['reports_to'].queryset = managers.order_by('first_name', 'last_name', 'email')
            self.fields['reports_to'].label_from_instance = lambda u: u.get_full_name() or u.email
            self.fields['reports_to'].widget.attrs['class'] = 'form-control'
            self.role_cards = [
                {'key': key, 'label': label, 'hint': hint, 'checked': (self['role'].value() or '') == key}
                for key, label, hint in self.ROLES
            ]
        if projects is None:
            del self.fields['projects']
        else:
            self.fields['projects'].queryset = projects
        # Nobody deactivates a new account, or their own; and your own password is changed under Edit Profile.
        if not instance or (editor and instance.pk == editor.pk):
            del self.fields['is_active'], self.fields['reset_password']
        for name in ('first_name', 'last_name', 'email'):
            self.fields[name].widget.attrs.update({'class': 'form-control', 'autocomplete': 'off'})

    def clean_email(self):
        from UserManagement.models import CustomUser
        email = self.cleaned_data['email'].strip()
        taken = CustomUser.objects.filter(email__iexact=email)
        if self.instance:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError('Another account already uses this email.')
        return email

    def clean(self):
        data = super().clean()
        if data.get('role') == 'importer' and 'reports_to' in self.fields and not data.get('reports_to'):
            self.add_error('reports_to', 'Choose the category manager this importer reports to.')
        return data
