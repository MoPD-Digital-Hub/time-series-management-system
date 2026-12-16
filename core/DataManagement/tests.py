"""Tests for the parts of Data Management where a mistake costs the most: who may save figures and what
happens to their verification, the Excel round trip, and who may manage users.

Run from core/:  python manage.py test DataManagement UserManagement
"""
import io
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from Base.models import AnnualData, Category, DataPoint, Indicator, Month, MonthData, Quarter, QuarterData, Topic
from UserManagement.models import CategoryAssignment, CustomUser


def make_user(name, **flags):
    return CustomUser.objects.create_user(
        username=name, email=f'{name}@example.test', password='x', first_name=name.title(), last_name='Test', **flags
    )


class Register(TestCase):
    """Two categories, an indicator of each frequency, and one account of every kind."""

    @classmethod
    def setUpTestData(cls):
        topic = Topic.objects.create(title_ENG='Economy', title_AMH='Economy')
        cls.prices = Category.objects.create(name_ENG='Prices', name_AMH='Prices', code='PR', topic=topic)
        cls.health = Category.objects.create(name_ENG='Health', name_AMH='Health', code='HE', topic=topic)
        cls.inflation = Indicator.objects.create(title_ENG='Headline inflation', code='PR-01', frequency='month', measurement_units='Percent')
        cls.inflation.for_category.add(cls.prices)
        cls.gdp = Indicator.objects.create(title_ENG='Real GDP', code='PR-02', frequency='quarter', measurement_units='Billion Birr')
        cls.gdp.for_category.add(cls.prices)
        cls.mortality = Indicator.objects.create(title_ENG='Under-five mortality', code='HE-01', frequency='annual', measurement_units='Per 1,000')
        cls.mortality.for_category.add(cls.health)
        cls.year = DataPoint.objects.create(year_EC=2019, year_GC='2026/27')
        cls.months = [Month.objects.create(month_ENG=name, month_AMH=name, number=n) for n, name in enumerate(['Meskerem', 'Tikimt', 'Hidar'], start=1)]
        cls.quarters = [Quarter.objects.create(title_ENG=f'Quarter {n}', title_AMH=f'Quarter {n}', number=n) for n in range(1, 5)]

        cls.admin = make_user('admin', is_superuser=True, is_staff=True)
        cls.manager = make_user('manager', is_category_manager=True)
        cls.other_manager = make_user('othermanager', is_category_manager=True)
        cls.importer = make_user('importer', is_importer=True, manager=cls.manager)
        cls.outsider = make_user('outsider')
        for person in (cls.manager, cls.importer):
            CategoryAssignment.objects.create(manager=person, category=cls.prices)
        CategoryAssignment.objects.create(manager=cls.other_manager, category=cls.health)

    def save(self, user, **item):
        self.client.force_login(user)
        item.setdefault('year_ec', 2019)
        return self.client.post(reverse('save_indicator_data_bulk'), json.dumps({'data': [item]}), content_type='application/json')

    def monthly(self, value, month=0):
        return dict(indicator_id=self.inflation.id, type='month', month_id=self.months[month].id, value=value)


class SaveFigures(Register):
    def test_signed_out_and_roleless_accounts_cannot_save(self):
        response = self.client.post(reverse('save_indicator_data_bulk'), '{}', content_type='application/json')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.save(self.outsider, **self.monthly('9.3')).status_code, 403)
        self.assertFalse(MonthData.objects.exists())

    def test_a_managers_new_value_is_verified_and_an_importers_waits(self):
        self.save(self.manager, **self.monthly('9.3', month=0))
        self.save(self.importer, **self.monthly('8.1', month=1))
        by_month = {row.for_month.number: row for row in MonthData.objects.all()}
        self.assertEqual((by_month[1].performance, by_month[1].is_verified), (9.3, True))
        self.assertEqual((by_month[2].performance, by_month[2].is_verified), (8.1, False))

    def test_an_importer_changing_an_approved_value_sends_it_back_for_review(self):
        self.save(self.manager, **self.monthly('9.3'))
        self.save(self.importer, **self.monthly('9.9'))
        row = MonthData.objects.get()
        self.assertEqual((row.performance, row.is_verified, row.submitted_by), (9.9, False, self.importer))

    def test_a_managers_change_keeps_a_value_verified(self):
        self.save(self.manager, **self.monthly('9.3'))
        self.save(self.manager, **self.monthly('9.4'))
        self.assertTrue(MonthData.objects.get().is_verified)

    def test_nobody_saves_outside_their_categories(self):
        reply = self.save(self.manager, indicator_id=self.mortality.id, type='annual', value='41').json()
        self.assertFalse(reply['results'][0]['ok'])
        self.assertFalse(AnnualData.objects.exists())
        self.assertTrue(self.save(self.admin, indicator_id=self.mortality.id, type='annual', value='41').json()['results'][0]['ok'])

    def test_a_comma_decimal_is_refused_not_guessed(self):
        reply = self.save(self.manager, **self.monthly('9,3')).json()
        self.assertFalse(reply['results'][0]['ok'])
        self.assertFalse(MonthData.objects.exists())
        self.save(self.manager, **self.monthly('1,234.5'))
        self.assertEqual(MonthData.objects.get().performance, 1234.5)

    def test_an_empty_value_clears_and_a_target_is_left_alone(self):
        self.save(self.manager, **self.monthly('9.3'))
        MonthData.objects.update(target=10)
        self.save(self.manager, **self.monthly(''))
        row = MonthData.objects.get()
        self.assertIsNone(row.performance)
        self.assertEqual(row.target, 10)


class ExcelRoundTrip(Register):
    def download(self, user, **query):
        self.client.force_login(user)
        response = self.client.get(reverse('data_entry_export'), {'year': 2019, **query})
        self.assertEqual(response.status_code, 200)
        return load_workbook(io.BytesIO(response.content))

    def upload(self, user, book, action='check'):
        self.client.force_login(user)
        out = io.BytesIO()
        book.save(out)
        return self.client.post(reverse('data_entry_import'), {'file': SimpleUploadedFile('sheet.xlsx', out.getvalue()), 'action': action})

    def test_each_template_has_its_own_sheet_and_all_has_three(self):
        self.assertEqual(self.download(self.admin, template='annual').sheetnames, ['Yearly', 'How to use'])
        self.assertEqual(self.download(self.admin, template='quarterly').sheetnames, ['Quarterly', 'How to use'])
        self.assertEqual(self.download(self.admin, template='monthly').sheetnames, ['Monthly', 'How to use'])
        self.assertEqual(self.download(self.admin, template='all').sheetnames, ['Yearly', 'Quarterly', 'Monthly', 'How to use'])

    def test_a_template_only_lists_what_the_person_may_edit(self):
        sheet = self.download(self.manager, template='monthly')['Monthly']
        self.assertEqual([row[1].value for row in sheet.iter_rows(min_row=2)], ['PR-01'])

    def test_check_changes_nothing_and_save_writes_every_sheet(self):
        book = self.download(self.admin, template='all')
        heads = {name: [cell.value for cell in book[name][1]] for name in ('Yearly', 'Quarterly', 'Monthly')}
        rows = {name: {row[1].value: row[0].row for row in book[name].iter_rows(min_row=2)} for name in heads}
        book['Yearly'].cell(row=rows['Yearly']['HE-01'], column=heads['Yearly'].index('2019') + 1, value=41)
        book['Quarterly'].cell(row=rows['Quarterly']['PR-02'], column=heads['Quarterly'].index('2019 Q2') + 1, value=8.8)
        book['Monthly'].cell(row=rows['Monthly']['PR-01'], column=heads['Monthly'].index('2019 Tikimt') + 1, value=9.3)
        book['Monthly'].cell(row=rows['Monthly']['PR-01'], column=heads['Monthly'].index('2019 Hidar') + 1, value='9,3')

        checked = self.upload(self.admin, book).json()
        self.assertEqual((checked['new'], checked['changed'], checked['error_count']), (3, 0, 1))
        self.assertEqual([sheet['name'] for sheet in checked['sheets']], ['Yearly', 'Quarterly', 'Monthly'])
        self.assertFalse(AnnualData.objects.exists() or QuarterData.objects.exists() or MonthData.objects.exists())

        self.assertEqual(self.upload(self.admin, book, action='save').json()['saved'], 3)
        self.assertEqual(AnnualData.objects.get().performance, 41)
        self.assertEqual(QuarterData.objects.get().for_quarter.number, 2)
        self.assertEqual(MonthData.objects.get().for_month.month_ENG, 'Tikimt')

    def test_an_importers_import_waits_for_review_and_stays_in_their_categories(self):
        MonthData.objects.create(indicator=self.inflation, for_datapoint=self.year, for_month=self.months[0], performance=9.0, is_verified=True)
        book = self.download(self.admin, template='all')
        monthly, yearly = book['Monthly'], book['Yearly']
        head = [cell.value for cell in monthly[1]]
        row = next(r[0].row for r in monthly.iter_rows(min_row=2) if r[1].value == 'PR-01')
        monthly.cell(row=row, column=head.index('2019 Meskerem') + 1, value=9.5)      # changes an approved value
        monthly.cell(row=row, column=head.index('2019 Tikimt') + 1, value=8.0)        # a new value
        other = next(r[0].row for r in yearly.iter_rows(min_row=2) if r[1].value == 'HE-01')
        yearly.cell(row=other, column=[c.value for c in yearly[1]].index('2019') + 1, value=41)   # not theirs

        reply = self.upload(self.importer, book, action='save').json()
        self.assertEqual(reply['saved'], 2)
        self.assertFalse(AnnualData.objects.exists())
        self.assertEqual(set(MonthData.objects.values_list('performance', 'is_verified')), {(9.5, False), (8.0, False)})

    def test_roleless_accounts_and_wrong_files_are_refused(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(reverse('data_entry_import'), {'action': 'check'}).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.post(reverse('data_entry_import'), {'file': SimpleUploadedFile('notes.txt', b'hello'), 'action': 'check'})
        self.assertEqual(response.status_code, 400)


class ManageUsers(Register):
    MODAL = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}

    def add(self, user, **fields):
        self.client.force_login(user)
        fields = {'first_name': 'New', 'last_name': 'Person', **fields}
        return self.client.post(reverse('user_add'), fields, **self.MODAL)

    def test_only_administrators_and_managers_reach_user_management(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('user_management_dashboard'), follow=False).status_code, 302)
        self.assertEqual(self.client.get(reverse('user_add')).status_code, 403)
        self.assertEqual(self.add(self.importer, email='x@example.test').status_code, 403)
        self.assertFalse(CustomUser.objects.filter(email='x@example.test').exists())

    def test_an_administrator_adds_each_role(self):
        self.assertEqual(self.add(self.admin, email='a@example.test', role='admin').status_code, 200)
        self.add(self.admin, email='m@example.test', role='manager', categories=[self.health.id])
        self.add(self.admin, email='i@example.test', role='importer', reports_to=self.manager.id, categories=[self.prices.id])
        a, m, i = (CustomUser.objects.get(email=f'{x}@example.test') for x in 'ami')
        self.assertTrue(a.is_superuser and a.is_staff)
        self.assertTrue(m.is_category_manager and not m.is_superuser)
        self.assertEqual(list(m.managed_categories.values_list('category_id', flat=True)), [self.health.id])
        self.assertTrue(i.is_importer and i.manager == self.manager)

    def test_an_importer_needs_someone_to_report_to(self):
        self.assertEqual(self.add(self.admin, email='i@example.test', role='importer').status_code, 422)
        self.assertFalse(CustomUser.objects.filter(email='i@example.test').exists())

    def test_a_new_account_gets_its_own_password_shown_once(self):
        first = self.add(self.admin, email='a@example.test', role='manager').json()['secret']['value']
        second = self.add(self.admin, email='b@example.test', role='manager').json()['secret']['value']
        self.assertNotEqual(first, second)
        self.assertGreaterEqual(len(first), 12)
        self.assertTrue(CustomUser.objects.get(email='a@example.test').check_password(first))
        self.assertFalse(CustomUser.objects.get(email='a@example.test').check_password('mopd@1234'))

    def test_resetting_a_password_replaces_it(self):
        self.client.force_login(self.admin)
        reply = self.client.post(reverse('user_edit', args=[self.importer.id]), {
            'first_name': 'Importer', 'last_name': 'Test', 'email': self.importer.email, 'role': 'importer',
            'reports_to': self.manager.id, 'categories': [self.prices.id], 'is_active': 'on', 'reset_password': 'on',
        }, **self.MODAL).json()
        self.importer.refresh_from_db()
        self.assertTrue(self.importer.check_password(reply['secret']['value']))
        self.assertFalse(self.importer.check_password('x'))

    def test_a_manager_adds_only_importers_with_their_own_categories(self):
        self.assertEqual(self.add(self.manager, email='i@example.test', role='admin', categories=[self.prices.id]).status_code, 200)
        person = CustomUser.objects.get(email='i@example.test')
        self.assertTrue(person.is_importer and not person.is_superuser and person.manager == self.manager)
        self.assertEqual(self.add(self.manager, email='j@example.test', categories=[self.health.id]).status_code, 422)

    def test_a_manager_cannot_open_accounts_that_are_not_their_importers(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse('user_edit', args=[self.admin.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('user_edit', args=[self.other_manager.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('user_edit', args=[self.importer.id])).status_code, 200)

    def test_nobody_changes_their_own_role_or_deactivates_themselves(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('user_edit', args=[self.admin.id]), {
            'first_name': 'Admin', 'last_name': 'Test', 'email': self.admin.email, 'role': 'importer',
        }, **self.MODAL)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_superuser and self.admin.is_active)

    def test_a_duplicate_email_is_reported(self):
        response = self.add(self.admin, email='MANAGER@example.test', role='manager')
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'already uses this email', status_code=422)


class ExplorerTopicOrder(Register):
    def test_regular_topics_come_before_initiatives(self):
        Topic.objects.create(title_ENG='Green Legacy', title_AMH='Green Legacy', is_initiative=True, rank=1)
        Topic.objects.create(title_ENG='Social Sectors', title_AMH='Social Sectors', rank=5)
        Topic.objects.create(title_ENG='Agriculture', title_AMH='Agriculture')          # no rank: after ranked ones
        self.client.force_login(self.admin)
        topics = self.client.get(reverse('data_explorer')).context['topics']
        names = [topic.title_ENG for topic in topics]
        self.assertEqual(names[-1], 'Green Legacy')
        self.assertEqual([topic.is_initiative for topic in topics], sorted(topic.is_initiative for topic in topics))
        self.assertLess(names.index('Social Sectors'), names.index('Agriculture'))
